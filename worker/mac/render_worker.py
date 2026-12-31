"""The renderer: claims render jobs from the worker API and draws them with Blender, on the CPU of the server (compose service `renderer`).
It also asks Agy or Claude for the scene designs and the edits of uploaded videos, through the CLI bridge (llm.py).

CLI: python render_worker.py [--once]
Settings come from the environment (or a .env next to this file, for a run by hand).

A video takes hours, so its design and finished frames are kept in WORK_DIR/drawn: a restart, an outage or a new voice track goes on
from there. They are removed after KEEP_DRAWN_DAYS.
"""
import argparse, hashlib, json, logging, os, shutil, signal, socket, subprocess, sys, tempfile, threading, time
import urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "motion"), str(HERE.parents[1] / "backend" / "worker"), str(HERE.parents[1] / "scripts")]
from render_motion import blender_path, font_files, render as render_motion, render_backdrop
from compose import ENCODERS, composite
import chapters
import llm
import scene_design
import curated_stages

log = logging.getLogger("render-worker")
HEARTBEAT_S, UNREACHABLE_S, POLL_S, KEEP_DRAWN_DAYS = 20, 120, 10, 3
FONTS = Path(os.environ.get("FPHOUSE_FONTS_DIR") or HERE.parents[1] / "fonts")


def settings(env_file=HERE / ".env"):
    values = {}
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                values[key.strip()] = value.strip().strip("\"'")
    values.update({k: v for k, v in os.environ.items() if v})
    missing = [k for k in ("WORKER_URL", "WORKER_TOKEN", "WORK_DIR") if not values.get(k)]
    if missing:
        sys.exit(f"ERROR: set {', '.join(missing)} in {env_file}")
    encoder = values.get("RENDER_ENCODER") or "libx264"
    if encoder not in ENCODERS:
        sys.exit(f"ERROR: RENDER_ENCODER must be one of {sorted(ENCODERS)}")
    host = socket.gethostname().split(".")[0]
    return {"url": values["WORKER_URL"].rstrip("/"), "token": values["WORKER_TOKEN"], "work": Path(values["WORK_DIR"]).expanduser(),
            "encoder": encoder, "name": values.get("WORKER_NAME") or f"{host}-render", "host": host}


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
                # the job was reassigned: stop Blender or ffmpeg now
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
        return inputs, files
    files = {"narration": download(api, job_id, inputs["narration"], src / "narration.wav")}
    if inputs["music"]:
        files["music"] = download(api, job_id, inputs["music"], src / "music")
    for i, cue in enumerate(inputs["sfx"]):
        files[f"sfx{i}"] = download(api, job_id, cue["file"], src / f"sfx{i:02d}")
    return inputs, files


def needs_motion(plan):
    return bool(plan["text"] or plan["counters"] or plan["callouts"]) or any(s["transition"] != "cut" for s in plan["scenes"])


def report(api, job_id, mp4, beat, attempts=6):
    """Hand the MP4 to the VM (QA and publishing read it there). Retries while the VM is away."""
    query = urllib.parse.urlencode({"worker": api.cfg["name"], "sha256": sha256(mp4), "encoder": api.cfg["encoder"]})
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


def ask(api, job_id, task):
    """llm.ask for this job, with its tokens recorded."""
    def call(messages, schema):
        started = time.monotonic()
        text, tin, tout, provider, model = llm.ask(messages, schema, timeout_s=900)
        try:
            api.json("POST", f"/remote/jobs/{job_id}/usage", {"worker": api.cfg["name"], "task": task, "provider": provider, "model": model,
                                                              "input_tokens": tin, "output_tokens": tout, "seconds": round(time.monotonic() - started, 1)})
        except (OSError, ValueError) as e:  # the answer is paid for: a missing count must not throw it away
            log.warning("tokens of job %s could not be recorded: %s", job_id, e)
        return text
    return call


def storyboard_job(api, job_id):
    """Send the transcript (text only) to Agy or Claude and hand the reply to the VM, which validates it."""
    beat = Heartbeat(api, job_id)
    beat.start()
    try:
        want = api.json("GET", f"/remote/jobs/{job_id}/inputs?" + urllib.parse.urlencode({"worker": api.cfg["name"]}))
        reply = ask(api, job_id, "curated_storyboard")([{"role": "system", "content": want["system"]}, {"role": "user", "content": want["prompt"]}], want["schema"])
        beat.check()
        api.json("POST", f"/remote/jobs/{job_id}/storyboard", {"worker": api.cfg["name"], "reply": reply})
        return True
    except llm.BudgetWait as e:
        return hand_back(api, job_id, e)
    except SystemExit:  # SIGTERM: a new version is being installed; hand the job back cleanly
        hand_back(api, job_id)
        raise
    except Exception as e:
        log.exception("storyboard job %s failed", job_id)
        report_failure(api, job_id, e)
        return False
    finally:
        beat.done.set()


def hand_back(api, job_id, wait=None):
    """The job goes back to the queue without a failed attempt, until the subscriptions answer again if that is what it waits for."""
    body = {"worker": api.cfg["name"], **({"retry_at": wait.retry_at.isoformat(), "why": str(wait)[:1000], "broken": wait.broken} if wait else {})}
    try:
        api.json("POST", f"/remote/jobs/{job_id}/release", body)
        log.info("job %s handed back: %s", job_id, wait or "stopping")
    except (OSError, ValueError):
        log.warning("could not hand job %s back; the VM requeues it when heartbeats stop", job_id)
    return False


def report_failure(api, job_id, e):
    detail = e.read().decode(errors="replace")[:500] if isinstance(e, urllib.error.HTTPError) else ""
    try:
        api.json("POST", f"/remote/jobs/{job_id}/fail", {"worker": api.cfg["name"], "error": f"{type(e).__name__}: {e} {detail}"[:4000]})
    except (OSError, ValueError):
        log.warning("could not report the failure; the VM requeues the job when heartbeats stop")


def prune_stale(root):
    if root.is_dir():
        cutoff = time.time() - KEEP_DRAWN_DAYS * 86400
        for old in root.iterdir():
            if old.stat().st_mtime < cutoff:
                shutil.rmtree(old, ignore_errors=True)


def drawn_folder(cfg, inputs):
    """Where the picture of exactly this video is kept. Sound is not part of it, so a new mix does not draw anything again."""
    seen = json.dumps([inputs[k] for k in ("storyboard", "words", "motion_plan")], sort_keys=True)
    folder = cfg["work"] / "drawn" / f"{Path(inputs['production_id']).name}-{hashlib.sha256(seen.encode()).hexdigest()[:12]}"
    folder.mkdir(parents=True, exist_ok=True)
    os.utime(folder)
    prune_stale(folder.parent)
    return folder


def draw(part, folder, call, check):
    """The text layer and the 3D scenes of a whole Short or of one chapter; finished pieces already in folder are used as they are.
    -> (overlay, backdrop) frame folders."""
    design = folder / "design.json"
    if design.is_file():
        part["motion_plan"]["scenes"] = json.loads(design.read_text())
    else:
        scene_design.design(part, call)
        design.write_text(json.dumps(part["motion_plan"]["scenes"]))
        log.info("%s scenes: %s", part["production_id"], " | ".join(s["shows"] for s in part["motion_plan"]["scenes"]))
    check()
    overlay = None
    if needs_motion(part["motion_plan"]):
        overlay = folder / "motion" / "frames"
        if not (folder / "motion" / "manifest.json").is_file():
            shutil.rmtree(folder / "motion", ignore_errors=True)
            render_motion(part["motion_plan"], folder / "motion")
    check()
    return overlay, render_backdrop(part["motion_plan"], folder / "backdrop")


def run_job(api, job):
    if job.get("kind") == "curated_storyboard":
        return storyboard_job(api, int(job["id"]))
    cfg, job_id = api.cfg, int(job["id"])
    cfg["work"].mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="job-", dir=cfg["work"]))
    beat = Heartbeat(api, job_id)
    beat.start()
    folder, rendered = None, False
    try:
        inputs, files = fetch(api, job_id, work)
        beat.check()
        call = ask(api, job_id, "scene_design")
        if inputs.get("curated"):  # the style's drawn layer over the speaker; captions stay ASS
            render_motion(curated_stages.motion_plan(inputs), work / "motion")
            mp4 = curated_stages.compose(work, inputs, files, ENCODERS[cfg["encoder"]], FONTS, work / "motion" / "frames")
        elif inputs["storyboard"].get("chapters"):
            prune_stale(cfg["work"] / "chapters")
            keep = cfg["work"] / "chapters" / Path(inputs["production_id"]).name
            mp4 = chapters.render_episode(work, inputs, files, FONTS, cfg["encoder"], keep, lambda part, to: draw(part, to, call, beat.check), beat.check)
        else:
            folder = drawn_folder(cfg, inputs)
            overlay, backdrop = draw(inputs, folder, call, beat.check)
            rendered = True
            mp4 = composite(work, inputs, files, overlay, FONTS, cfg["encoder"], backdrop)
        beat.check()
        result = report(api, job_id, mp4, beat)
        shutil.rmtree(cfg["work"] / "chapters" / Path(inputs["production_id"]).name, ignore_errors=True)
        log.info("job %s done: %s %s MB", job_id, result["production_id"], result["mb"])
        return True
    except llm.BudgetWait as e:
        return hand_back(api, job_id, e)
    except Exception as e:
        if beat.lost.is_set():
            log.info("job %s was taken back by the server", job_id)
            return False
        log.exception("job %s failed", job_id)
        if folder and job["attempts"] >= 2 and not rendered and not isinstance(e, subprocess.TimeoutExpired):
            # what is kept may be what fails: the next try starts from a new design (but keep frames on timeout or upload errors)
            shutil.rmtree(folder, ignore_errors=True)
        report_failure(api, job_id, e)
        return False
    except SystemExit:  # SIGTERM: a new version is being installed; the frames drawn so far are kept
        hand_back(api, job_id)
        raise
    finally:
        beat.done.set()
        shutil.rmtree(work, ignore_errors=True)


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
    blender_path()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    for left in cfg["work"].glob("job-*"):  # of a run that was killed
        shutil.rmtree(left, ignore_errors=True)
    prune_stale(cfg["work"] / "chapters")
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
