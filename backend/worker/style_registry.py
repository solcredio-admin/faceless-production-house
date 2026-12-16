"""Visual styles (styles/<id>/): the storyboard stage queries them with find() and load().

CLI: python style_registry.py <style-id> out.mp4   renders that style's short example.
"""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from string import Template

# The repo root locally, /app in the container.
STYLES = Path(os.environ.get("STYLES_DIR") or next(
    (p / "styles" for p in Path(__file__).resolve().parents if (p / "styles" / "registry.json").is_file()), "styles"))

# Styles made from a reference in the dashboard live on a persistent volume, so an image swap keeps them. Unset = repo only.
EXTRA = Path(os.environ["STYLES_EXTRA_DIR"]) if os.environ.get("STYLES_EXTRA_DIR") else None


def write_dir():
    """Where drafts and approvals are written: the extra folder when there is one, else the repo's."""
    return EXTRA or STYLES


def folder_of(style_id):
    """The repo's style folder, else the extra one. Callers pass ids already checked against the registry or the draft pattern."""
    return STYLES / style_id if (STYLES / style_id).is_dir() or not EXTRA else EXTRA / style_id


TYPES = {"object": dict, "array": list, "string": str, "number": (int, float), "integer": int}
KEYWORDS = {"type", "enum", "pattern", "minimum", "maximum", "required", "properties", "additionalProperties", "items", "minItems"}


def validate(value, schema, at="style"):
    """The subset of JSON Schema that styles/schema.json uses. An unknown keyword is an error, never silently skipped."""
    def fail(why):
        raise ValueError(f"{at}: {why}")
    if set(schema) - KEYWORDS:
        fail(f"unsupported schema keyword {sorted(set(schema) - KEYWORDS)}")
    if "type" in schema and (not isinstance(value, TYPES[schema["type"]]) or isinstance(value, bool)):
        fail(f"expected {schema['type']}")
    if "enum" in schema and value not in schema["enum"]:
        fail(f"{value!r} is not one of {schema['enum']}")
    if "pattern" in schema and not re.search(schema["pattern"], value):
        fail(f"{value!r} does not match {schema['pattern']}")
    if "minimum" in schema and value < schema["minimum"]:
        fail(f"below {schema['minimum']}")
    if "maximum" in schema and value > schema["maximum"]:
        fail(f"above {schema['maximum']}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        missing = [k for k in schema.get("required", []) if k not in value]
        extra = [k for k in value if k not in props]
        if missing:
            fail(f"missing {missing}")
        if extra and schema.get("additionalProperties") is False:
            fail(f"unknown keys {extra}")
        for k, v in value.items():
            if k in props:
                validate(v, props[k], f"{at}.{k}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            fail(f"needs at least {schema['minItems']} items")
        for i, v in enumerate(value):
            validate(v, schema.get("items", {}), f"{at}[{i}]")


def extra_registry():
    path = EXTRA / "registry.json" if EXTRA else None
    return json.loads(path.read_text())["styles"] if path and path.is_file() else []


def registry():
    base = json.loads((STYLES / "registry.json").read_text())["styles"]
    return base + [s for s in extra_registry() if s["id"] not in {b["id"] for b in base}]


def find(*tags):
    """Registered style ids, best tag overlap first. Without tags, all of them in registry order."""
    scored = [(len(set(tags) & set(s["tags"])), s["id"]) for s in registry()]
    return [i for n, i in sorted(scored, key=lambda x: -x[0]) if n or not tags]


def load(style_id, draft=False):
    """A validated style.json plus 'dir', the style's folder. draft=True also reads an unapproved draft."""
    folder = folder_of(style_id)
    is_draft = draft and re.fullmatch(r"[a-z0-9-]+", style_id) and (folder / "DRAFT").is_file()
    if not is_draft and style_id not in {s["id"] for s in registry()}:
        raise ValueError(f"unknown style {style_id!r}; registered: {find()}")
    style = json.loads((folder / "style.json").read_text())
    validate(style, json.loads((STYLES / "schema.json").read_text()))
    if style["id"] != style_id:
        raise ValueError(f"{style_id}: style.json says id {style['id']!r}")
    if style["shot_length_s"]["min"] > style["shot_length_s"]["max"]:
        raise ValueError(f"{style_id}: shot_length_s min is above max")
    for needed in ("SKILL.md", style["motion"]):
        if not (folder / needed).is_file():
            raise ValueError(f"{style_id}: missing {needed}")
    return {**style, "dir": str(folder)}


def render_example(style_id, out, draft=False):
    """Render the style's example. motion/*.py runs in Blender; motion/*.txt is an ffmpeg filter graph."""
    from animate import bgr
    style, out = load(style_id, draft), Path(out).resolve()
    motion = Path(style["dir"]) / style["motion"]
    values = dict(style["palette"], **{f"{k}_ass": bgr(v) + "&" for k, v in style["palette"].items()},
                  font_display=style["fonts"]["display"], font_body=style["fonts"]["body"])
    with tempfile.TemporaryDirectory() as tmp:
        encode = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)]
        if motion.suffix == ".py":
            blender = os.environ.get("BLENDER") or shutil.which("blender") or "/Applications/Blender.app/Contents/MacOS/Blender"
            subprocess.run([blender, "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(motion),
                            "--", str(Path(style["dir"]) / "style.json"), tmp], check=True, timeout=1800)
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", "30", "-i", "%04d.png", *encode]
        else:
            for ass in motion.parent.glob("*.ass"):
                (Path(tmp) / ass.name).write_text(Template(ass.read_text()).substitute(values))
            graph = Template(motion.read_text().strip()).substitute(values)
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-filter_complex", graph, "-map", "[v]", *encode]
        subprocess.run(cmd, cwd=tmp, check=True, timeout=600)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(render_example(*sys.argv[1:]))
