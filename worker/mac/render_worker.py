"""Mac render worker: claims render jobs from the VM worker API over the tailnet and renders them here.
It also runs the curated storyboard step with Claude, through this Mac's own Claude Code login (no API key).

CLI: python render_worker.py [--once]
Settings come from worker/mac/.env (see .env.example) or the environment. Normally run by launchd (install_agent.py).

Local work is deleted only after the NAS copy is verified AND the VM has accepted the upload. Failed jobs stay in WORK_DIR.
"""
import argparse, fcntl, hashlib, json, logging, os, shutil, socket, subprocess, sys, tempfile, threading, time
import urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "motion"), str(HERE.parents[1] / "backend" / "worker"), str(HERE.parents[1] / "scripts")]
from render_motion import font_files, render as render_motion, render_backdrop
from compose import ENCODERS, composite
import claude_cli
import chapters
import scene_design
import curated_stages

log = logging.getLogger("render-worker")
HEARTBEAT_S, UNREACHABLE_S, POLL_S = 20, 120, 10
FONTS = Path(os.environ.get("FPHOUSE_FONTS_DIR") or HERE.parents[1] / "fonts")


def settings(env_file=HERE / ".env"):
    values = {}
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                values[key.strip()] = value.strip().strip("\"'")
    values.update({k: v for k, v in os.environ.items() if v})
    missing = [k for k in ("WORKER_URL", "WORKER_TOKEN", "NAS_STAGING_DIR") if not values.get(k)]
    if missing:
        sys.exit(f"ERROR: set {', '.join(missing)} in {env_file}")
    encoder = values.get("RENDER_ENCODER") or "libx264"
    if encoder not in ENCODERS:
        sys.exit(f"ERROR: RENDER_ENCODER must be one of {sorted(ENCODERS)}")
    host = socket.gethostname().split(".")[0]
    return {"url": values["WORKER_URL"].rstrip("/"), "token": values["WORKER_TOKEN"], "nas": Path(values["NAS_STAGING_DIR"]),
            "work": Path(values.get("WORK_DIR") or Path.home() / "Library/Application Support/FPHouse/render").expanduser(),
            "encoder": encoder, "name": values.get("WORKER_NAME") or f"{host}-render", "host": host,
            "staging_is_local": values.get("STAGING_IS_LOCAL") == "1"}


class Api:
    """The VM worker API. Remembers when it last answered, so claiming stops after a long outage."""

    def __init__(self, cfg, clock=time.monotonic):
        self.cfg, self.clock = cfg, clock
        self.last_answer = clock()

    def unreachable(self):
        return self.clock() - self.last_answer >= UNREACHABLE_S

    def open(self, method, path, data=None, headers=None, timeout=30):
        req = urllib.request.Request(self.cfg["url"] + path, data=data, method=method,
                                     headers={"Authorization": f"Bearer {self.cfg['token']}", **(headers or {})})
        try:
            response = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError:
            self.last_answer = self.clock()  # an error status still means the VM is there
            raise
        self.last_answer = self.clock()
        return response

    def json(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        with self.open(method, path, data, {"Content-Type": "application/json"}) as r:
            return json.load(r)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        if hasattr(fcntl, "F_NOCACHE"):
            fcntl.fcntl(f.fileno(), fcntl.F_NOCACHE, 1)  # read the NAS copy back from the share, not from our page cache
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Heartbeat(threading.Thread):
    """Beats every 20 s while a job runs. `lost` is set if the VM says the job is no longer ours."""

    def __init__(self, api, job_id, interval=HEARTBEAT_S):
        super().__init__(daemon=True)
        self.api, self.job_id, self.interval = api, job_id, interval
        self.done, self.lost = threading.Event(), threading.Event()

    def beat(self):
        try:
            self.api.json("POST", f"/remote/jobs/{self.job_id}/heartbeat", {"worker": self.api.cfg["name"], "host": self.api.cfg["host"]})
        except urllib.error.HTTPError as e:
            if e.code == 409:
                self.lost.set()
                # switched off in the dashboard (or the job was reassigned): stop Blender, ffmpeg or Claude now
                subprocess.run(["pkill", "-P", str(os.getpid())], capture_output=True)
            log.warning("heartbeat job %s: HTTP %s", self.job_id, e.code)
        except (OSError, ValueError) as e:
            log.warning("heartbeat job %s: %s", self.job_id, e)

    def run(self):
        while True:
            self.beat()
            if self.done.wait(self.interval):
                return

    def check(self):
        if self.lost.is_set():
            raise RuntimeError("the VM took this job back")


def download(api, job_id, ref, dest):
    query = urllib.parse.urlencode({"worker": api.cfg["name"]})
    with api.open("GET", f"/remote/jobs/{job_id}/files/{int(ref['id'])}?{query}", timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    if sha256(dest) != ref["sha256"]:
        raise RuntimeError(f"download of {dest.name} does not match its sha256")
    return dest


def fetch(api, job_id, work):
    inputs = api.json("GET", f"/remote/jobs/{job_id}/inputs?" + urllib.parse.urlencode({"worker": api.cfg["name"]}))
    src = work / "inputs"
    src.mkdir()
    (src / "inputs.json").write_text(json.dumps(inputs, indent=2))
    if inputs.get("curated"):
        files = {"source": download(api, job_id, inputs["source"], src / "source.mp4")}
        for i, b in enumerate(inputs["broll"]):
            files[f"broll{i}"] = download(api, job_id, b["file"], src / f"broll{i:02d}.mp4")
        return inputs, files
    files = {"narration": download(api, job_id, inputs["narration"], src / "narration.wav")}
    if inputs["music"]:
        files["music"] = download(api, job_id, inputs["music"], src / "music")
    for item in inputs["footage"]:
        n = int(item["scene"])
        files[f"scene{n}"] = download(api, job_id, item, src / f"scene{n:02d}.mp4")
    for i, cue in enumerate(inputs["sfx"]):
        files[f"sfx{i}"] = download(api, job_id, cue["file"], src / f"sfx{i:02d}")
    return inputs, files


def needs_motion(plan):
    return bool(plan["text"] or plan["counters"] or plan["callouts"]) or any(s["transition"] != "cut" for s in plan["scenes"])


def upload_to_nas(source, dest):
    """Copy under a temporary name, verify the bytes on the share, then rename into place."""
    want = sha256(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    shutil.copyfile(source, part)
    if sha256(part) != want:
        raise RuntimeError(f"NAS copy {part} does not match the local render")
    os.replace(part, dest)
    return want


def report(api, job_id, mp4, sha, nas_path, beat, attempts=6):
    """Hand the MP4 to the VM (QA and publishing read it there). Retries while the VM is away."""
    query = urllib.parse.urlencode({"worker": api.cfg["name"], "sha256": sha, "nas_path": nas_path, "encoder": api.cfg["encoder"]})
    data = mp4.read_bytes()
    for attempt in range(attempts):
        beat.check()
        try:
            with api.open("PUT", f"/remote/jobs/{job_id}/output?{query}", data, {"Content-Type": "video/mp4"}, timeout=600) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code < 500:
                raise
            error = e
        except OSError as e:
            error = e
        log.warning("upload to the VM failed (%s/%s): %s", attempt + 1, attempts, error)
        time.sleep(min(15 * 2 ** attempt, 120))
    raise RuntimeError(f"the VM did not accept the upload: {error}")


def storyboard_job(api, job_id):
    """Send the transcript (text only) to Claude and hand the reply to the VM, which validates it."""
    cfg = api.cfg
    beat = Heartbeat(api, job_id)
    beat.start()
    try:
        ask = api.json("GET", f"/remote/jobs/{job_id}/inputs?" + urllib.parse.urlencode({"worker": cfg["name"]}))
        if not ask.get("cli_subs", True) or claude_cli.is_killed():
            raise RuntimeError("CLI subscription kill switch is active")
        reply, usage = claude_cli.complete(None, "claude", [{"role": "system", "content": ask["system"]},
                                                            {"role": "user", "content": ask["prompt"]}], schema=ask["schema"])
        beat.check()
        api.json("POST", f"/remote/jobs/{job_id}/storyboard",
                 {"worker": cfg["name"], "reply": reply, "model": usage.get("model") or "claude-opus-5-5",
                  **{k: usage.get(k, 0) for k in ("input_tokens", "output_tokens", "seconds")}})
        log.info("job %s storyboard accepted via %s (%s)", job_id, usage.get("provider", "cli"), usage.get("model", ""))
        return True
    except Exception as e:
        log.exception("storyboard job %s failed", job_id)
        report_failure(api, job_id, e)
        return False
    finally:
        beat.done.set()


def report_failure(api, job_id, e):
    detail = e.read().decode(errors="replace")[:500] if isinstance(e, urllib.error.HTTPError) else ""
    try:
        api.json("POST", f"/remote/jobs/{job_id}/fail", {"worker": api.cfg["name"], "error": f"{type(e).__name__}: {e} {detail}"[:4000]})
    except (OSError, ValueError):
        log.warning("could not report the failure; the VM requeues the job when heartbeats stop")


def run_job(api, job):
    if job.get("kind") == "curated_storyboard":
        return storyboard_job(api, int(job["id"]))
    cfg, job_id = api.cfg, int(job["id"])
    cfg["work"].mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f"job-{job_id}-", dir=cfg["work"]))
    beat = Heartbeat(api, job_id)
    beat.start()
    try:
        inputs, files = fetch(api, job_id, work)
        beat.check()
        if inputs.get("curated"):  # the style's Blender layer over the speaker; captions stay ASS
            render_motion(curated_stages.motion_plan(inputs), work / "motion")
            beat.check()
            mp4 = curated_stages.compose(work, inputs, files, ENCODERS[cfg["encoder"]], FONTS, work / "motion" / "frames")
        else:
            def draw(part, folder):
                """The text layer and, for Blender videos, the 3D scenes of a whole Short or of one chapter."""
                overlay = backdrop = None
                if needs_motion(part["motion_plan"]):
                    render_motion(part["motion_plan"], folder / "motion")
                    overlay = folder / "motion" / "frames"
                beat.check()
                if part.get("visuals") == "blender":  # full 3D scenes instead of stock footage
                    if not inputs.get("cli_subs", True) or claude_cli.is_killed():
                        raise RuntimeError("CLI subscription kill switch is active")
                    usage = scene_design.design(part)  # shortcut: this CLI call is not in ai_usage, send it with the output to count it
                    (folder / "design.json").write_text(json.dumps(part["motion_plan"]["scenes"]))
                    log.info("job %s scenes designed via %s (%s) in %s s: %s", job_id, usage.get("provider", "cli"),
                             usage.get("model", ""), usage["seconds"], " | ".join(s["shows"] for s in part["motion_plan"]["scenes"]))
                    beat.check()
                    backdrop = render_backdrop(part["motion_plan"], folder / "backdrop")
                    beat.check()
                return overlay, backdrop

            if inputs["storyboard"].get("chapters"):
                # shortcut: chapters of an episode that never finishes stay here (about 100 MB), delete them by hand if they pile up
                keep = cfg["work"] / "chapters" / Path(inputs["production_id"]).name
                mp4 = chapters.render_episode(work, inputs, files, FONTS, cfg["encoder"], keep, draw, beat.check)
            else:
                overlay, backdrop = draw(inputs, work)
                mp4 = composite(work, inputs, files, overlay, FONTS, cfg["encoder"], backdrop)
        beat.check()
        dest = cfg["nas"] / Path(inputs["production_id"]).name / f"job-{job_id}" / "final.mp4"
        sha = upload_to_nas(mp4, dest)
        result = report(api, job_id, mp4, sha, str(dest), beat)
        shutil.rmtree(work)  # only now: verified on the NAS and accepted by the VM
        shutil.rmtree(cfg["work"] / "chapters" / Path(inputs["production_id"]).name, ignore_errors=True)
        if cfg.get("staging_is_local"):  # no NAS share on this Mac: the VM has the file, don't fill the disk
            shutil.rmtree(dest.parent, ignore_errors=True)
        else:
            # Prune old staging folders (>24h) once accepted by the VM so NAS staging never grows unbounded
            cutoff = time.time() - 86400
            try:
                for pdir in cfg["nas"].iterdir():
                    if pdir.is_dir() and pdir != dest.parent.parent and pdir.stat().st_mtime < cutoff:
                        shutil.rmtree(pdir, ignore_errors=True)
            except OSError:
                pass
        log.info("job %s done: %s %s MB", job_id, result["production_id"], result["mb"])
        return True
    except Exception as e:
        if beat.lost.is_set():
            shutil.rmtree(work, ignore_errors=True)  # the server has the job again
            log.info("job %s handed back to the server", job_id)
            return False
        log.exception("job %s failed; local work kept in %s", job_id, work)
        report_failure(api, job_id, e)
        return False
    finally:
        beat.done.set()


def step(api):
    """One poll: returns None if nothing was claimed, else whether the job succeeded."""
    cfg = api.cfg
    if api.unreachable():  # stop claiming; only probe until the VM answers again
        try:
            api.open("GET", "/health", timeout=10).close()
            log.info("VM API is back; claiming again")
        except OSError as e:
            log.warning("VM API unreachable for %s s or more, not claiming: %s", UNREACHABLE_S, e)
        return None
    if not cfg["nas"].is_dir():  # claiming now would only burn a render attempt
        log.warning("NAS staging folder %s is not mounted, not claiming", cfg["nas"])
        return None
    try:
        job = api.json("POST", "/remote/claim", {"worker": cfg["name"], "host": cfg["host"],
                                              "kinds": ["render", "curated_storyboard"]})["job"]
    except urllib.error.HTTPError as e:
        log.warning("claim refused: HTTP %s %s", e.code, e.read().decode(errors="replace")[:200])
        return None
    except (OSError, ValueError) as e:
        log.warning("claim failed: %s", e)
        return None
    return run_job(api, job) if job else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true", help="run at most one job, then exit (1 if it failed)")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = settings()
    font_files(["Anton", "DejaVu Sans"])  # fail at start, not mid-render
    api = Api(cfg)
    log.info("%s polling %s, encoder %s", cfg["name"], cfg["url"], cfg["encoder"])
    if a.once:
        sys.exit(1 if step(api) is False else 0)
    while True:
        try:
            if step(api) is None:
                time.sleep(POLL_S)
        except Exception:
            log.exception("worker loop error")
            time.sleep(POLL_S)


if __name__ == "__main__":
    main()
