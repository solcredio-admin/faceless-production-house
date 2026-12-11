"""The SFX library: audio lives on the NAS (SFX_LIBRARY_DIR), the repo keeps only sfx/manifest.json."""
import hashlib, json, os, shutil
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "sfx" / "manifest.json"
LICENSES = ("CC0-1.0", "CC-BY-4.0", "Pixabay Content License", "owned")
KINDS = ("whoosh", "click", "pop", "impact", "riser")
AUDIO = (".wav", ".ogg", ".mp3", ".flac")


def library_dir():
    value = os.environ.get("SFX_LIBRARY_DIR", "")
    env = ROOT / "worker" / "mac" / ".env"
    if not value and env.exists():
        value = next((line.partition("=")[2].strip() for line in env.read_text().splitlines() if line.startswith("SFX_LIBRARY_DIR=")), "")
    if not value:
        raise SystemExit("set SFX_LIBRARY_DIR (a folder on the NAS) in worker/mac/.env")
    folder = Path(value).expanduser().resolve()
    if folder == ROOT or ROOT in folder.parents:
        raise SystemExit("SFX_LIBRARY_DIR is inside the repository; licensed audio is never stored there")
    if not folder.is_dir():
        raise SystemExit(f"{folder} does not exist (is the NAS mounted?)")
    return folder


def entries(manifest=None):
    path = manifest or MANIFEST
    return json.loads(path.read_text())["files"] if path.exists() else []


def add(source_file, pack, kind, source, license, attribution="", manifest=None):
    source_file, manifest = Path(source_file), manifest or MANIFEST
    if license not in LICENSES:
        raise SystemExit(f"license must be one of: {', '.join(LICENSES)}")
    if kind not in KINDS:
        raise SystemExit(f"kind must be one of: {', '.join(KINDS)}")
    if not source.strip():
        raise SystemExit("say where the file came from (--source URL, or how you made it)")
    if license == "CC-BY-4.0" and not attribution.strip():
        raise SystemExit("CC-BY needs --attribution")
    if not pack.replace("-", "").isalnum():
        raise SystemExit("pack must be letters, digits and hyphens")
    if source_file.suffix.lower() not in AUDIO or not source_file.is_file():
        raise SystemExit(f"not an audio file: {source_file}")
    sha = hashlib.sha256(source_file.read_bytes()).hexdigest()
    rel = f"{pack}/{kind}-{sha[:12]}{source_file.suffix.lower()}"
    dest = library_dir() / rel
    dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(source_file, dest)
    files = [f for f in entries(manifest) if f["file"] != rel]
    files.append({"file": rel, "pack": pack, "kind": kind, "source": source, "license": license,
                  "attribution": attribution, "sha256": sha, "added": date.today().isoformat()})
    manifest.parent.mkdir(exist_ok=True)
    manifest.write_text(json.dumps({"files": sorted(files, key=lambda f: f["file"])}, indent=2) + "\n")
    return rel


def verify(manifest=None):
    """Problems: files missing or changed on the NAS, and files there that the manifest does not cover."""
    folder, files = library_dir(), entries(manifest)
    problems = []
    for f in files:
        path = folder / f["file"]
        if not path.is_file():
            problems.append(f"missing: {f['file']}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != f["sha256"]:
            problems.append(f"changed: {f['file']}")
    known = {f["file"] for f in files}
    problems += [f"no license on record: {p.relative_to(folder)}" for p in sorted(folder.rglob("*"))
                 if p.suffix.lower() in AUDIO and str(p.relative_to(folder)) not in known]
    return problems
