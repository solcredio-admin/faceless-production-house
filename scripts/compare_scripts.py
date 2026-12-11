#!/usr/bin/env python3
"""Run the structured script step on three test topics with one provider, then write a side-by-side report.

  .venv/bin/python scripts/compare_scripts.py writer --url http://127.0.0.1:18080/v1
  .venv/bin/python scripts/compare_scripts.py claude          # paid; key from ANTHROPIC_API_KEY or .env
  .venv/bin/python scripts/compare_scripts.py claude --pro    # no key: Claude Code on your own login (test only)

Each run saves docs/script-test/<provider>.json and rebuilds docs/SCRIPT_REVISION_TEST.md from what is there.
Fact sheets are fetched once and reused, so both providers get identical input.
"""
import argparse, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend" / "worker"), str(ROOT / "scripts")]
import claude_cli, production, script_revision  # noqa: E402

OUT = ROOT / "docs" / "script-test"
# settings.content (0005), channels' qa (0008) and first persona (0007), as seeded
CFG = {"short": {"min_words": 110, "max_words": 190, "target_words": 150}, "max_script_similarity": 0.45,
       "banned_phrases": ["in this video", "smash that like", "don't forget to subscribe", "as an ai", "let's dive in", "buckle up"]}
TOPICS = [
    ("FTX", "FTX", "vox-explainer", {"min_words": 120, "max_words": 190, "max_hook_words": 20, "min_specificity": 7.0},
     {"temperature": 0.6, "style": "a calm, precise analyst who explains the business mechanics behind events, never hype or advice"}),
    ("Voyager 1", "Voyager 1", "blender-3d", {"min_words": 110, "max_words": 185, "max_hook_words": 16, "min_specificity": 5.0},
     {"temperature": 0.8, "style": "an awe-driven explainer who makes scale, distance and physics feel tangible"}),
    ("Antikythera mechanism", "Antikythera mechanism", "flat-2d", {"min_words": 120, "max_words": 190, "max_hook_words": 22, "min_specificity": 6.0},
     {"temperature": 0.75, "style": "a measured documentary narrator with vivid scene-setting and period detail"}),
]


class Settings:
    """Stands in for the database: hands llm.complete the provider config and keeps no usage rows."""
    def __init__(self, cfg):
        self.cfg = cfg

    def execute(self, sql, args):
        row = (self.cfg,)
        return type("Cursor", (), {"fetchone": lambda _: row})()


def load_env():
    env = ROOT / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        k, sep, v = line.partition("=")
        if sep and v.strip() and not k.startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def run(provider, url, attempts, pro=False):
    cfg = ({"provider": "anthropic", "model": "claude-opus-5-5", "api_key_env": "ANTHROPIC_API_KEY", "effort": "medium",
            "usd_per_1k_input": 0.004, "usd_per_1k_output": 0.02} if provider == "claude"
           else {"base_url": url, "model": "qwen3-4b-instruct-2507-q4_k_m", "temperature": 0.8, "timeout_s": 900})
    if pro:
        script_revision.llm.complete = claude_cli.complete
    model = cfg["model"] + (" through Claude Code on a Pro login" if pro else "")
    sheets_file = OUT / "factsheets.json"
    sheets = json.loads(sheets_file.read_text()) if sheets_file.exists() else {}
    results = {}
    for title, article, style, profile, persona in TOPICS:
        if title not in sheets:
            sheets[title] = production.fact_sheet(title, article)
            sheets_file.write_text(json.dumps(sheets, indent=1, ensure_ascii=False))
        passed, log = script_revision.generate(
            Settings(cfg), sheets[title], persona, style, CFG, profile,
            production.generation_targets(CFG, profile)[1], role=provider, attempts=attempts)
        results[title] = {"style": style, "passed": passed, "attempts": log}
        last = log[-1]
        print(f"{title}: {'PASS' if passed else 'FAIL'} after {len(log)}, {last['words']} words, "
              f"{last['seconds']}s, failed={[k for k, v in last['checks'].items() if not v]}", flush=True)
        (OUT / f"{provider}.json").write_text(json.dumps({"model": model, "results": results}, indent=1, ensure_ascii=False))


def report():
    runs = {p: json.loads(f.read_text()) for p in ("writer", "claude") if (f := OUT / f"{p}.json").exists()}
    names = {"writer": "Local", "claude": "Claude"}
    cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
    md = ["# Script revision: local model vs Claude", "",
          ", ".join(f"{names[p]}: `{r['model']}`" for p, r in runs.items()) + "".join(f". {names[p]}: no results" for p in names if p not in runs), ""]
    for title, *_ in TOPICS:
        got = {p: r["results"][title] for p, r in runs.items() if title in r["results"]}
        if not got:
            continue
        last = {p: g["attempts"][-1] for p, g in got.items()}
        md += [f"## {title} (style {next(iter(got.values()))['style']})", "",
               "| | " + " | ".join(names[p] for p in got) + " |", "|---" * (len(got) + 1) + "|",
               "| Result | " + " | ".join("PASS" if g["passed"] else "FAIL" for g in got.values()) + " |"]
        for label, key in (("Attempts", "attempt"), ("Words", "words"), ("Seconds (last attempt)", "seconds"), ("Cost USD (last attempt)", "cost_usd")):
            md.append(f"| {label} | " + " | ".join("not billed" if key == "cost_usd" and not a[key] else str(round(a[key], 4)) for a in last.values()) + " |")
        for check in dict.fromkeys(k for a in last.values() for k in a["checks"]):
            md.append(f"| {check} | " + " | ".join({True: "ok", False: "**fail**", None: "n/a"}[a["checks"].get(check)] for a in last.values()) + " |")
        md.append("| Numbers not on the sheet | " + " | ".join(", ".join(a["stray_numbers"]) or "none" for a in last.values()) + " |")
        md += ["", "| Part | " + " | ".join(names[p] for p in got) + " |", "|---" * (len(got) + 1) + "|"]
        for part in script_revision.PARTS:
            md.append(f"| {part} | " + " | ".join(cell(a["parts"].get(part, "(no usable reply)")) for a in last.values()) + " |")
        for p, a in last.items():
            md += ["", f"### {names[p]} claims", "", "| Claim | Fact-sheet line |", "|---|---|"]
            md += [f"| {cell(c['claim'])} | [{c['fact']}] {cell(c['line'] or 'NO SUCH LINE')} |" for c in a["claims"]]
        md.append("")
    notes = OUT / "notes.md"  # written by hand after reading the scripts
    md += [notes.read_text()] if notes.exists() else []
    (ROOT / "docs" / "SCRIPT_REVISION_TEST.md").write_text("\n".join(md))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("provider", choices=["writer", "claude", "report"])
    ap.add_argument("--url", default="http://127.0.0.1:18080/v1")
    ap.add_argument("--pro", action="store_true")
    ap.add_argument("--attempts", type=int, default=3)
    args = ap.parse_args()
    load_env()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.provider != "report":
        run(args.provider, args.url, args.attempts, args.pro)
    report()
