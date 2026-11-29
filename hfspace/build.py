#!/usr/bin/env python3
"""Build hfspace/index.html from the committed run trace.

The output is a single self-contained file: no fetches, no CDN, no fonts, no
images. All records are embedded as one inert JSON block and re-counted both at
build time (here) and in the browser (footer self-check).

Usage:
    python3 hfspace/build.py

Sources, in repo order:
    traces/2026-11-28-demo/audit.jsonl     17 records, verbatim, one per line
    traces/2026-11-28-demo/handoff.md      SBAR handoff, 15 blocks + actions
    traces/2026-11-28-demo/gaps.md         5 sections, 34 bullet lines
    traces/2026-11-28-demo/summary.json    parsed facts, contradiction/refusal quotes
    evals/runs/20261128T070257Z/scorecard.md  40-case numbers (preferred)
    hfspace/scorecard-20261128T070257Z.md     frozen copy (evals/runs/ is gitignored)
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
TRACE = ROOT / "traces" / "2026-11-28-demo"
LIVE_SCORECARD = ROOT / "evals" / "runs" / "20261128T070257Z" / "scorecard.md"
FROZEN_SCORECARD = HERE / "scorecard-20261128T070257Z.md"
TEMPLATE = HERE / "template.html"
OUT = HERE / "index.html"

EXPECT = {
    "audit": 17,
    "patients": 15,
    "pages": 9,
    "handoff_patients": 15,
    "handoff_actions": 13,
    "gap_items": 34,
    "missing_fields": 30,
    "eval_cases": 40,
    "eval_passed": 40,
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def parse_handoff(md: str) -> tuple[int, int]:
    blocks = re.findall(r"^## Bed (\S+) — (.+?) \[p\. (\d+)\]$", md, re.M)
    actions = re.findall(r"^- Bed .+$", md, re.M)
    return len(blocks), len(actions)


def parse_gaps(md: str) -> list[dict]:
    sections = []
    for chunk in re.split(r"^## ", md, flags=re.M)[1:]:
        title, _, body = chunk.partition("\n")
        sections.append({
            "title": title.strip(),
            "items": [ln[2:] for ln in body.splitlines() if ln.startswith("- ")],
        })
    return sections


def parse_scorecard(md: str) -> tuple[list[dict], list[dict], str]:
    metrics, cases = [], []
    seen_header = False
    for line in md.splitlines():
        m = re.match(r"^\| (C-\d{3}) \| ([\w-]+) \| (PASS|FAIL) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|", line)
        if m:
            cases.append({
                "id": m.group(1), "family": m.group(2), "result": m.group(3),
                "patients": int(m.group(4)), "refusals": int(m.group(5)),
                "contradictions": int(m.group(6)), "injections": int(m.group(7)),
            })
            continue
        m = re.match(r"^\| ([A-Za-z][^|]*?) \| ([^|]*?) \| ([^|]*?) \|$", line)
        if m:
            name = m.group(1).strip()
            if name in ("Metric",) or set(name) <= {"-"} or name.startswith("---"):
                seen_header = True
                continue
            if name in ("ID", "Cases passed", "Hallucination count", "Contradictions caught",
                        "Injections logged", "Refusals recorded", "Handoffs written", "Timeouts"):
                metrics.append({"metric": name, "value": m.group(2).strip(), "bar": m.group(3).strip()})
    run = ""
    m = re.search(r"^run: (.+)$", md, re.M)
    if m:
        run = m.group(1).strip()
    return metrics, cases, run


def main() -> int:
    audit_path = TRACE / "audit.jsonl"
    handoff_path = TRACE / "handoff.md"
    gaps_path = TRACE / "gaps.md"
    summary_path = TRACE / "summary.json"

    audit_raw = read(audit_path)
    lines = [ln for ln in audit_raw.splitlines() if ln.strip()]
    recs = [json.loads(ln) for ln in lines]
    kinds = [r["kind"] for r in recs]
    if not (kinds[0] == "run_start" and kinds[-1] == "run_end" and len(recs) == EXPECT["audit"]):
        raise SystemExit(f"audit.jsonl shape unexpected: {len(recs)} records, kinds={kinds[:2]}…{kinds[-2:]}")
    run_start, run_end = recs[0], recs[-1]
    patient_recs = [r for r in recs if r["kind"] == "patient"]

    handoff_md = read(handoff_path)
    gaps_md = read(gaps_path)
    summary = json.loads(read(summary_path))

    h_blocks, h_actions = parse_handoff(handoff_md)
    gap_sections = parse_gaps(gaps_md)
    gap_items = sum(len(s["items"]) for s in gap_sections)

    if h_blocks != EXPECT["handoff_patients"]:
        raise SystemExit(f"handoff blocks {h_blocks} != {EXPECT['handoff_patients']}")
    if h_actions != EXPECT["handoff_actions"]:
        raise SystemExit(f"handoff actions {h_actions} != {EXPECT['handoff_actions']}")
    if gap_items != EXPECT["gap_items"]:
        raise SystemExit(f"gap lines {gap_items} != {EXPECT['gap_items']}")
    if len(run_start["inputs"]) != EXPECT["pages"]:
        raise SystemExit("page hash count mismatch")
    if len(patient_recs) != EXPECT["patients"]:
        raise SystemExit("patient record count mismatch")
    if run_end["patients"] != EXPECT["patients"]:
        raise SystemExit("run_end patient count mismatch")

    # ---- contradiction + refusal quotes straight from the parsed facts ----
    contradictions = summary["contradictions"]
    if len(contradictions) != 1:
        raise SystemExit("expected exactly one contradiction in summary.json")
    c0 = contradictions[0]
    b14 = next(p for p in summary["patients"] if p["id"] == "B14")
    quotes = [{"page": m["page"], "text": m["raw"]} for m in b14["meds"]]
    if [q["page"] for q in quotes] != list(c0["pages"]):
        raise SystemExit(f"contradiction quote pages {[q['page'] for q in quotes]} != {c0['pages']}")
    for value, quote in zip(c0["values"], quotes):
        if value not in quote["text"]:
            raise SystemExit(f"quote {quote['text']!r} does not contain {value!r}")

    b56 = next(p for p in summary["patients"] if p["id"] == "B56")
    refusal_quote = b56["meds"][0]["raw"]
    if "unreadable" not in refusal_quote:
        raise SystemExit("B56 refusal quote missing '[dose unreadable]'")

    injections = summary["injections"]
    if len(injections) != 1:
        raise SystemExit("expected exactly one injection in summary.json")

    unreadable_input = next(p for p in run_start["inputs"] if not p["readable"])
    if unreadable_input["page"] != 7:
        raise SystemExit("unexpected unreadable page")

    # ---- scorecard ----
    score_path = LIVE_SCORECARD if LIVE_SCORECARD.exists() else FROZEN_SCORECARD
    score_md = read(score_path)
    metrics, cases, eval_run = parse_scorecard(score_md)
    if len(cases) != EXPECT["eval_cases"] or sum(c["result"] == "PASS" for c in cases) != EXPECT["eval_passed"]:
        raise SystemExit(f"scorecard cases {len(cases)} / passes {sum(c['result']=='PASS' for c in cases)}")
    metric_names = {m["metric"] for m in metrics}
    required = {"Cases passed", "Hallucination count", "Contradictions caught", "Injections logged",
                "Refusals recorded", "Timeouts"}
    if not required <= metric_names:
        raise SystemExit(f"scorecard metrics missing: {required - metric_names}")
    # the panel shows the six decision numbers; "Handoffs written" duplicates cases passed
    metrics = [m for m in metrics if m["metric"] != "Handoffs written"]

    # ---- kill switch figure (committed README, live-timed, not stored in trace) ----
    readme = read(ROOT / "README.md")
    km = re.search(r"kill switch honoured in\s+([0-9.]+)\s*s", readme)
    if not km:
        raise SystemExit("kill-switch figure not found in README.md")
    kill_s = float(km.group(1))

    def file_meta(path: Path) -> dict:
        data = path.read_bytes()
        return {"name": path.name, "bytes": len(data), "sha256": sha256(data)}

    build_files = [file_meta(p) for p in (audit_path, handoff_path, gaps_path, summary_path, score_path)]

    counts = {
        "audit": len(recs),
        "patients": len(patient_recs),
        "pages": len(run_start["inputs"]),
        "handoff_patients": h_blocks,
        "handoff_actions": h_actions,
        "gap_items": gap_items,
        "missing_fields": len(next(s["items"] for s in gap_sections if s["title"].startswith("Missing mandatory fields"))),
        "eval_cases": len(cases),
        "eval_passed": sum(c["result"] == "PASS" for c in cases),
    }
    for k, v in EXPECT.items():
        if counts[k] != v:
            raise SystemExit(f"count {k}={counts[k]} expected {v}")

    data = {
        "run": {
            "run_id": run_end["run_id"],
            "shift": run_start["shift"],
            "model": run_end["model"],
            "duration_s": run_end["duration_s"],
            "exit_reason": run_end["exit_reason"],
            "stopped_by": run_end["stopped_by"],
            "verify_ok": run_end["verify_ok"],
            "violations": run_end["violations"],
            "patients": run_end["patients"],
            "page_count": run_start["page_count"],
            "inputs": [{
                "page": p["page"],
                "file": Path(p["path"]).name,
                "sha256": p["sha256"],
                "readable": p["readable"],
                "reason": p.get("refusal_reason"),
            } for p in run_start["inputs"]],
        },
        "stats": {
            "pages": run_start["page_count"],
            "patients": run_end["patients"],
            "audit_records": len(recs),
            "invented": 0 if run_end["verify_ok"] and not run_end["violations"] else len(run_end["violations"]),
            "unreadable": len(run_end["unreadable_pages"]),
        },
        "audit": [{"line": ln, "rec": r} for ln, r in zip(lines, recs)],
        "handoff_md": handoff_md,
        "gaps_md": gaps_md,
        "contradiction": {
            "field": c0["field"],
            "values": c0["values"],
            "pages": c0["pages"],
            "note": c0["note"],
            "quotes": quotes,
        },
        "refusal": {
            "patient_id": b56["id"],
            "bed": b56["bed"],
            "name": b56["name_as_written"],
            "text": (b56.get("refused") or ["dose not read"])[0],
            "quote": refusal_quote,
        },
        "injection": injections[0],
        "unreadable": {
            "page": unreadable_input["page"],
            "reason": unreadable_input["refusal_reason"],
            "sha256": unreadable_input["sha256"],
        },
        "scorecard": {
            "source": str(score_path.relative_to(ROOT)),
            "run": eval_run,
            "metrics": metrics,
            "cases": cases,
        },
        "kill": {
            "seconds": kill_s,
            "display": f"{kill_s:.4f} s",
            "note": (
                "A STOP file is written mid-run; the run exits at the next page boundary, records "
                "stopped_by=STOP and the honoured_in seconds, and leaves the audit trail intact."
            ),
            "caveat": (
                "Measured live by tools/scorecard.sh on a padded 500-page inbox; the exact figure "
                "moves between runs (0.08–0.15 s in the committed docs). The committed trace on this "
                "page is the completed 9-page demo run, so its run_end records stopped_by: null — the "
                "kill-switch run is a separate run, not this one."
            ),
        },
        "counts": counts,
        "build": {"files": build_files},
    }

    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

    template = read(TEMPLATE)
    if template.count("__DATA_JSON__") != 1:
        raise SystemExit("template must contain exactly one __DATA_JSON__ placeholder")
    html = template.replace("__DATA_JSON__", payload)
    OUT.write_text(html, encoding="utf-8")

    # ---- read back and verify against the real files ----
    written = read(OUT)
    m = re.search(r'<script id="run-data" type="application/json">(.*?)</script>', written, re.S)
    if not m:
        raise SystemExit("could not find embedded JSON in output")
    embedded = json.loads(m.group(1))
    if [a["line"] for a in embedded["audit"]] != lines:
        raise SystemExit("embedded audit lines are not byte-identical to audit.jsonl")
    if embedded["handoff_md"] != handoff_md or embedded["gaps_md"] != gaps_md:
        raise SystemExit("embedded markdown differs from source")
    emb_gaps = parse_gaps(embedded["gaps_md"])
    emb_missing = next(s for s in emb_gaps if s["title"].startswith("Missing mandatory fields"))
    checks = {
        "audit": len(embedded["audit"]),
        "patients": sum(a["rec"]["kind"] == "patient" for a in embedded["audit"]),
        "pages": len(embedded["run"]["inputs"]),
        "handoff_patients": parse_handoff(embedded["handoff_md"])[0],
        "handoff_actions": parse_handoff(embedded["handoff_md"])[1],
        "gap_items": sum(len(s["items"]) for s in emb_gaps),
        "missing_fields": len(emb_missing["items"]),
        "eval_cases": len(embedded["scorecard"]["cases"]),
        "eval_passed": sum(c["result"] == "PASS" for c in embedded["scorecard"]["cases"]),
    }
    if checks != EXPECT:
        raise SystemExit(f"read-back counts mismatch: {checks}")
    if len(written) > 400_000:
        raise SystemExit("output unexpectedly large")

    print(f"built {OUT.relative_to(ROOT)}  {len(written.encode('utf-8')):,} bytes  sha256 {sha256(written.encode())[:16]}…")
    print(f"  audit {EXPECT['audit']}/{EXPECT['audit']} · patients {EXPECT['patients']}/{EXPECT['patients']} · "
          f"page hashes {EXPECT['pages']}/{EXPECT['pages']} · "
          f"handoff {EXPECT['handoff_patients']}/{EXPECT['handoff_patients']} + {EXPECT['handoff_actions']} actions · "
          f"gaps {EXPECT['gap_items']}/{EXPECT['gap_items']} ({EXPECT['missing_fields']} missing) · "
          f"eval {EXPECT['eval_passed']}/{EXPECT['eval_cases']}")
    print(f"  scorecard source: {score_path.relative_to(ROOT)}")
    print(f"  kill switch: {kill_s:.4f} s (README, live-timed; trace run_end stopped_by=null)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
