#!/usr/bin/env python3
"""Replace WORKER_TOKEN on emeruth, in n8n and (if present) in local worker/mac/.env for bin/fph. Never prints a token.

  python3 scripts/rotate_worker_token.py --check   look only, change nothing
  python3 scripts/rotate_worker_token.py           replace it, in a gap between jobs (waits up to 20 minutes)
  python3 scripts/rotate_worker_token.py --now     do not wait for a gap: running jobs start again (never cuts an upload)
  python3 scripts/rotate_worker_token.py --mac     only copy the current token to local worker/mac/.env (for bin/fph)

If any check on emeruth or n8n fails, the old token is put back everywhere.
"""
import fcntl, json, os, re, secrets, signal, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path

HOST = os.environ.get("FPH_HOST", "emeruth")
WORKER = os.environ.get("FPH_WORKER", "http://100.97.186.49:3023")
N8N = os.environ.get("FPH_N8N", "http://100.97.186.49:5678/api/v1")
WAIT_S = int(os.environ.get("FPH_WAIT_S", "1200"))
READY_S = int(os.environ.get("FPH_READY_S", "180"))


def say(text):
    try:
        print(text, flush=True)
    except OSError:
        pass  # the connection dropped: the undo must still run


def status(url, token=None):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def read(path, key):
    m = re.search(rf"^{key}=(.*)$", path.read_text(), re.M)
    if not m or not m[1].strip().strip("\"'"):
        raise RuntimeError(f"{key} is not set in {path}")
    return m[1].strip().strip("\"'")


def write(path, token):
    text, n = re.subn(r"^WORKER_TOKEN=.*$", lambda _: f"WORKER_TOKEN={token}", path.read_text(), flags=re.M)
    if n != 1:
        raise RuntimeError(f"expected one WORKER_TOKEN line in {path}, found {n}")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.new-")  # mkstemp makes it readable by the owner only
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


# ---------- on emeruth ----------

def run(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(f"{' '.join(cmd[:4])} failed: {r.stderr.strip()[-300:]}")
    return r.stdout


class Server:
    def __init__(self):
        self.dir = Path(os.environ.get("FPH_DIR", Path.home() / "compose/fphouse"))
        os.chdir(self.dir)
        self.env = self.dir / ".env"
        self.old = read(self.env, "WORKER_TOKEN")
        self.key = read(self.env, "N8N_API_KEY")
        self.cred = json.loads((self.dir / ".n8n-state.json").read_text())["FPH worker token"]

    def running(self):
        return run("docker", "compose", "exec", "-T", "db", "psql", "-qtA", "-U", "fphouse", "-d", "fphouse", "-c",
                   "SELECT kind FROM jobs WHERE status='running'").split()

    def n8n_token(self):
        out = run("docker", "exec", "n8n", "n8n", "export:credentials", f"--id={self.cred}", "--decrypted")
        return json.JSONDecoder().raw_decode(out[out.index("["):])[0][0]["data"]["value"].removeprefix("Bearer ")

    def set_n8n(self, token):
        body = {"data": {"name": "Authorization", "value": f"Bearer {token}"}}
        req = urllib.request.Request(f"{N8N}/credentials/{self.cred}", json.dumps(body).encode(), method="PATCH",
                                     headers={"X-N8N-API-KEY": self.key, "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=20).close()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"n8n refused the update (HTTP {e.code})") from None
        if self.n8n_token() != token:
            raise RuntimeError("n8n did not keep the new login")

    def restart(self, token):
        """Same images, new setting; then wait until the services work with this token."""
        write(self.env, token)
        run("docker", "compose", "up", "-d", "--no-deps", "--pull", "never", "worker", "dashboard", "renderer")
        end = time.monotonic() + READY_S
        while status(f"{WORKER}/workers", token) != 200 or not self.dashboard_ok():
            if time.monotonic() > end:
                raise RuntimeError(f"FPHouse did not accept the token within {READY_S} seconds")
            time.sleep(2)
        try:  # it reads the token only when it starts
            run("systemctl", "--user", "restart", "fphouse-cli-bridge")
            say("ok: restarted the Claude/Agy bridge")
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:  # LLM calls wait until the bridge restarts
            say(f"WARNING: the Claude/Agy bridge still has the previous token (LLM calls will wait). On emeruth run: systemctl --user restart fphouse-cli-bridge ({e})")

    def dashboard_ok(self):
        js = "fetch(process.env.WORKER_URL+'/workers',{headers:{Authorization:'Bearer '+process.env.WORKER_TOKEN}}).then(r=>console.log(r.status),()=>console.log(0))"
        try:
            return run("docker", "compose", "exec", "-T", "dashboard", "node", "-e", js).strip() == "200"
        except RuntimeError:
            return False  # still starting

    def check(self):
        problems = [text for ok, text in (
            (status(f"{WORKER}/workers", self.old) == 200, "the worker does not accept the current token"),
            (status(f"{WORKER}/workers", "wrong") == 401, "the worker does not refuse a wrong token"),
            (self.dashboard_ok(), "the dashboard cannot reach the worker"),
            (self.n8n_token() == self.old, "n8n holds a different token")) if not ok]
        if problems:
            raise RuntimeError("; ".join(problems))
        say("ok: the worker, dashboard and n8n all work with the current token")
        jobs = self.running()
        say(f"jobs running now: {', '.join(jobs) or 'none'}")

    def wait_for_gap(self, now):
        # renderer checkpoints finished frames and hands jobs back on SIGTERM, so render/curated_storyboard never block rotation
        end, told = time.monotonic() + WAIT_S, 0
        while jobs := [j for j in self.running() if j == "publish" or (not now and j not in ("render", "curated_storyboard"))]:
            if time.monotonic() > end:
                raise RuntimeError(f"still busy ({', '.join(jobs)}). Try later, or add --now")
            if time.monotonic() > told + 60:
                print(f"waiting for a gap between jobs: {', '.join(jobs)}", flush=True)
                told = time.monotonic()
            time.sleep(2)

    def rotate(self, now):
        with open(os.environ.get("FPH_LOCK", "/tmp/fph-update.lock"), "a") as lock:  # keeps update-worker.sh (cron) out
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("FPHouse is installing an update. Try again in a few minutes") from None
            self.check()
            self.set_n8n(self.old)  # proves n8n can be updated, before anything changes
            self.wait_for_gap(now)
            new = secrets.token_hex(32)
            print("replacing the token", flush=True)  # the last point where a closed connection stops it
            try:
                self.restart(new)
                say("ok: the worker, dashboard and renderer use the new token")
                self.set_n8n(new)
                say("ok: n8n uses the new token")
                if status(f"{WORKER}/workers", self.old) != 401:
                    raise RuntimeError("the old token still works")
                say("ok: the old token is refused")
            except BaseException as e:
                say(f"FAILED: {e or type(e).__name__}. Putting the old token back")
                for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                    signal.signal(sig, signal.SIG_IGN)
                failed = []
                for undo in (self.restart, self.set_n8n):  # try both, even if the first fails
                    try:
                        undo(self.old)
                    except Exception as err:
                        failed.append(str(err))
                raise RuntimeError("the old token is back and working" if not failed else
                                   f"UNDO INCOMPLETE, needs attention: {'; '.join(failed)}") from None


# ---------- on the Mac ----------

def mac():
    env = Path(__file__).resolve().parent.parent / "worker/mac/.env"
    if not env.is_file():
        return say("this Mac has no worker/mac/.env, so there is nothing to update here")
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", HOST, "grep '^WORKER_TOKEN=' ~/compose/fphouse/.env"], capture_output=True, text=True, timeout=60)
    m = re.search(r"^WORKER_TOKEN=(.+)$", r.stdout, re.M)
    if not m:
        raise RuntimeError(f"could not read the token from {HOST}; run again with --mac")
    token = m[1].strip().strip("\"'")
    write(env, token)
    job = f"gui/{os.getuid()}/net.solcredio.fphouse.render"
    if subprocess.run(["launchctl", "print", job], capture_output=True).returncode == 0:
        subprocess.run(["launchctl", "kickstart", "-k", job], check=True, capture_output=True)
        say("ok: restarted the renderer on this Mac")
    if status(f"{WORKER}/workers", token) != 200:
        raise RuntimeError("this Mac has the new token but could not reach the worker. Check Tailscale, then run again with --mac")
    say("ok: this Mac uses the new token")


def main(args):
    allowed_server = {(), ("--check",), ("--now",)}
    allowed_client = {(), ("--check",), ("--now",), ("--mac",)}
    if "--server" in args:
        rest = tuple(a for a in args if a != "--server")
        if len(args) - len(rest) != 1 or rest not in allowed_server:
            sys.exit(__doc__)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
        signal.signal(signal.SIGHUP, lambda *_: sys.exit("stopped"))
        server = Server()
        return server.check() if "--check" in args else server.rotate("--now" in args)
    if tuple(args) not in allowed_client:
        sys.exit(__doc__)
    if "--mac" not in args:
        with open(__file__) as me:
            if subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", HOST,
                               " ".join(["python3 -u - --server", *args])], stdin=me).returncode:
                sys.exit(1)
        if "--check" in args:
            return say("Nothing was changed.")
    mac()
    say("Done.")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (RuntimeError, OSError, KeyError, ValueError, subprocess.SubprocessError) as e:
        sys.exit(f"ERROR: {e}")
