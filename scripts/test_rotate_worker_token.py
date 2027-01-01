"""rotate_worker_token.py against a pretend emeruth: no network, Docker or real token. Run: python3 scripts/test_rotate_worker_token.py"""
import contextlib, io, json, os, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import rotate_worker_token as r

OLD = "old-token"


def scenario(fail=None, jobs=(), now=False):
    """Returns (error or None, token in .env, token in n8n, token the worker accepts, output)."""
    with tempfile.TemporaryDirectory() as d:
        d, w = Path(d), {"live": OLD, "n8n": OLD, "ups": 0, "bridge": OLD, "services": []}
        (d / ".env").write_text(f"A=1\nWORKER_TOKEN={OLD}\nN8N_API_KEY=k\n")
        (d / ".n8n-state.json").write_text(json.dumps({"FPH worker token": "id"}))
        os.environ.update(FPH_DIR=str(d), FPH_LOCK=str(d / "lock"))
        r.WAIT_S = r.READY_S = 0

        class Fake(r.Server):
            def running(self): return list(jobs)
            def n8n_token(self): return w["n8n"]
            def dashboard_ok(self): return True
            def set_n8n(self, token):
                if fail == "n8n" and token != OLD: raise RuntimeError("n8n refused the update (HTTP 500)")
                w["n8n"] = token

        def docker(*cmd):
            token = r.read(d / ".env", "WORKER_TOKEN")
            if cmd[0] == "systemctl":
                if fail == "bridge": raise RuntimeError("systemctl failed")
                w["bridge"] = token
                return ""
            w["ups"] += 1
            w["services"] = list(cmd[-3:])
            if token != OLD and fail == "interrupt": raise KeyboardInterrupt
            w["live"] = "nobody" if token != OLD and fail == "start" else token
            return ""
        def status(url, token=None):
            return 200 if token == w["live"] or (fail == "old works" and token == OLD) else 401
        class Gone(io.StringIO):
            def write(self, text):
                if fail == "gone" and "replacing" in text: raise BrokenPipeError
                return super().write(text)
        r.run, r.status, out, err = docker, status, Gone(), None
        with contextlib.redirect_stdout(out):
            try:
                Fake().rotate(now)
            except (RuntimeError, BrokenPipeError) as e:
                err = str(e)
        assert (d / ".env").stat().st_mode & 0o077 == 0 or w["ups"] == 0
        assert (d / ".env").read_text().startswith("A=1\n") and len(list(d.glob(".env*"))) == 1
        env = r.read(d / ".env", "WORKER_TOKEN")
        assert env not in out.getvalue() + str(err), "a token was printed"
        assert w["bridge"] == (OLD if fail == "bridge" else env), "the bridge holds another token"
        assert ("WARNING" in out.getvalue()) == (fail == "bridge")
        return err, env, w["n8n"], w["live"], w["ups"], w["services"]


err, env, n8n, live, _, services = scenario()
assert err is None and env == n8n == live != OLD and len(env) == 64
assert services == ["worker", "dashboard", "renderer"], services
for fail in ("start", "n8n", "old works", "interrupt"):
    err, env, n8n, live, _, _ = scenario(fail)
    assert err == "the old token is back and working" and env == n8n == live == OLD, (fail, err)
err, env, n8n, live, _, _ = scenario("bridge")
assert err is None and env == n8n == live != OLD  # a bridge that will not restart does not undo the rest
err, env, _, _, ups, _ = scenario(jobs=["script"])
assert "still busy (script)" in err and env == OLD and ups == 0
assert scenario(jobs=["script"], now=True)[0] is None
assert scenario(jobs=["render"])[0] is None  # renderer hands its job back and resumes from kept frames
assert "publish" in scenario(jobs=["publish"], now=True)[0]  # an upload is never cut
err, env, _, _, ups, _ = scenario("gone")
assert err is not None and env == OLD and ups == 0  # client went away while waiting: nothing changes

# Invalid flag combinations are rejected before touching anything
for bad in (["--check", "--mac"], ["--now", "--mac"], ["--check", "--now"], ["--server", "--mac"], ["--server", "--server"]):
    try:
        r.main(bad)
        raise AssertionError(f"expected SystemExit for {bad}")
    except SystemExit:
        pass

# write() does not interpret backslashes as regex backreferences
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / ".env"
    p.write_text("WORKER_TOKEN=old\n")
    r.write(p, r"tok\1en")
    assert r.read(p, "WORKER_TOKEN") == r"tok\1en"

print("ok")
