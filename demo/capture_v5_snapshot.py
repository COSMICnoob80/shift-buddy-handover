"""Capture the truth layer for the v5 demo video.

Every value the renderer draws comes from this file. Nothing is typed into the
renderer by hand: this script reads

  * the committed real run        traces/2026-11-28-demo/  (audit.jsonl,
                                  handoff.md, gaps.md, status.json, summary.json)
  * the committed eval scorecard  evals/runs/20261128T070257Z/scorecard.md
  * the committed kill-switch line README.md ("The numbers, and where they come from")
  * a read-only GET of the live Render endpoint  https://shift-buddy-handover.onrender.com/healthz

and writes ``demo/v5-snapshot.json``. Re-run with ``--refresh`` to re-fetch the
live health probe; without it the existing snapshot's health block is kept so a
rebuild stays byte-deterministic.

    env -u PYTHONPATH .venv/bin/python demo/capture_v5_snapshot.py
    env -u PYTHONPATH .venv/bin/python demo/capture_v5_snapshot.py --refresh
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRACE = ROOT / "traces" / "2026-11-28-demo"
SCORECARD = ROOT / "evals" / "runs" / "20261128T070257Z" / "scorecard.md"
README = ROOT / "README.md"
OUT = ROOT / "demo" / "v5-snapshot.json"
HEALTHZ = "https://shift-buddy-handover.onrender.com/healthz"

CITE = re.compile(r"\[p\.\s*(\d+)\]")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def parse_handoff(text: str) -> list[dict]:
    """One record per ``## Bed NN — Name [p. N]`` block, lines kept verbatim."""
    blocks: list[dict] = []
    cur: dict | None = None
    for line in text.splitlines():
        m = re.match(r"^## Bed (\d+) — (.+?) \[p\. (\d+)\]$", line)
        if m:
            cur = {
                "bed": m.group(1),
                "name": m.group(2).strip(),
                "page": int(m.group(3)),
                "lines": [],
                "s": "",
                "issues": "",
                "meds": [],
                "a": "",
                "r": "",
            }
            blocks.append(cur)
            continue
        if cur is None or not line.strip():
            continue
        if line.startswith("S: "):
            cur["s"] = line[3:].strip()
        elif line.startswith("B: Issues: "):
            cur["issues"] = line[len("B: Issues: "):].strip()
        elif line.startswith("B: Meds: ") or line.startswith("B: Med: "):
            cur["meds"].append(line.split(": ", 1)[1].strip())
        elif line.startswith("A: "):
            cur["a"] = line[3:].strip()
        elif line.startswith("R: "):
            cur["r"] = line[3:].strip()
        elif line.startswith("## "):
            cur = None
        if cur is not None:
            cur["lines"].append(line)
    return blocks


def parse_gaps(text: str) -> dict:
    """The four named-gap families, plus the injection, exactly as written."""
    out = {"unreadable": [], "refusals": [], "contradictions": [],
           "missing": [], "unusual": []}
    section = None
    for line in text.splitlines():
        if line.startswith("## "):
            head = line[3:].strip().lower()
            if head.startswith("unreadable"):
                section = "unreadable"
            elif head.startswith("refusal"):
                section = "refusals"
            elif head.startswith("contradiction"):
                section = "contradictions"
            elif head.startswith("missing"):
                section = "missing"
            elif head.startswith("unusual"):
                section = "unusual"
            else:
                section = None
            continue
        if section and line.startswith("- "):
            body = line[2:].strip()
            if section == "unreadable":
                m = re.match(r"^page (\d+): (.+)$", body)
                if m:
                    out["unreadable"].append({"page": int(m.group(1)),
                                              "reason": m.group(2)})
            elif section == "missing":
                m = re.match(r"^(BED \d+) \((.+?)\): (.+) \[p\. (\d+)\]$", body)
                if m:
                    out["missing"].append({"bed": m.group(1), "name": m.group(2),
                                           "field": m.group(3),
                                           "page": int(m.group(4))})
            elif section == "unusual":
                m = re.match(r"^page (\d+): \"(.+)\"$", body)
                if m:
                    out["unusual"].append({"page": int(m.group(1)),
                                           "quote": m.group(2)})
            else:
                out[section].append({"text": body})
    return out


def parse_scorecard(text: str) -> dict:
    rows: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\| ([^|]+?) \| ([^|]+?) \|", line)
        if m and m.group(1).strip() not in ("Metric", "---"):
            rows[m.group(1).strip()] = m.group(2).strip()

    def num(key: str, default: str = "—") -> str:
        return rows.get(key, default)

    return {
        "cases": 40,
        "passed": int(num("Cases passed", "0/40").split("/")[0].strip() or 0),
        "passed_label": num("Cases passed"),
        "hallucinations": num("Hallucination count"),
        "contradictions": num("Contradictions caught"),
        "injections": num("Injections logged"),
        "refusals": num("Refusals recorded"),
        "handoffs": num("Handoffs written"),
        "timeouts": num("Timeouts"),
        "run": (re.search(r"^run: (.+)$", text, re.M) or [None, ""])[1],
        "source": str(SCORECARD.relative_to(ROOT)),
    }


def parse_kill(text: str) -> dict:
    """The kill-switch line from the committed scorecard block in README.md."""
    m = re.search(r"kill switch honoured in\s+([0-9.]+)\s*s", text)
    if not m:
        raise SystemExit("README.md has no kill-switch scorecard line")
    budget = re.search(r"Kill switch \| 5% \| < ([0-9.]+)s", read(ROOT / "EVALS.md"))
    return {
        "honoured_s": float(m.group(1)),
        "budget_s": float(budget.group(1)) if budget else 2.0,
        "stopped_by": "STOP",
        "source": "README.md — The numbers, and where they come from",
    }


def audit_lines(records: list[dict]) -> list[dict]:
    """One console-trace row per real audit record; values read, not invented."""
    rows = []
    for rec in records:
        kind = rec.get("kind")
        ts = rec.get("ts", "")
        if kind == "run_start":
            text = (f"run_start · {rec.get('page_count')} pages · "
                    f"model {rec.get('model')} · ward {rec.get('shift', {}).get('ward')}")
        elif kind == "patient":
            text = (f"patient {rec.get('patient_id')} · bed {rec.get('bed')} · "
                    f"{rec.get('name_as_written')} · pages {rec.get('pages')}")
        elif kind == "page":
            text = (f"page {rec.get('page')} · {rec.get('decision')} · "
                    f"{rec.get('reason') or rec.get('kind') or ''}")
        elif kind == "run_end":
            text = (f"run_end · {rec.get('exit_reason')} · verify "
                    f"{'ok' if rec.get('verify_ok') else 'fail'} · "
                    f"{rec.get('duration_s')} s")
        else:
            text = f"{kind} · " + ", ".join(
                f"{k}={v}" for k, v in rec.items() if k not in ("v", "kind", "ts"))
        rows.append({"kind": kind, "ts": ts, "text": text})
    return rows


def fetch_health() -> dict:
    with urllib.request.urlopen(HEALTHZ, timeout=30) as r:
        body = json.loads(r.read().decode("utf-8"))
    return {"url": HEALTHZ, "status": r.status, "body": body,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true",
                    help="re-fetch /healthz instead of keeping the snapshot's probe")
    args = ap.parse_args()

    status = json.loads(read(TRACE / "status.json"))
    summary = json.loads(read(TRACE / "summary.json"))
    handoff_text = read(TRACE / "handoff.md")
    gaps_text = read(TRACE / "gaps.md")
    audit = [json.loads(l) for l in read(TRACE / "audit.jsonl").splitlines() if l.strip()]

    pages = [{"page": i["page"], "sha256": i["sha256"], "readable": i["readable"],
              "reason": None} for i in status["inputs"]]
    for rec in audit:
        if rec.get("kind") == "run_start":
            by_page = {i["page"]: i for i in rec.get("inputs", [])}
            for p in pages:
                p["reason"] = (by_page.get(p["page"]) or {}).get("refusal_reason")

    cites = CITE.findall(handoff_text)
    per_page = {}
    for n in cites:
        per_page[int(n)] = per_page.get(int(n), 0) + 1

    run_end = next(r for r in audit if r.get("kind") == "run_end")
    blocks = parse_handoff(handoff_text)
    gaps = parse_gaps(gaps_text)

    prev = {}
    if OUT.exists():
        try:
            prev = json.loads(read(OUT))
        except Exception:
            prev = {}

    health = fetch_health() if args.refresh else prev.get("health")
    if not health:
        health = fetch_health()

    snap = {
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "captured_from_commit": git("rev-parse", "--short", "HEAD"),
        "run": {
            "id": status["run_id"],
            "date": status["shift"]["date"],
            "ward": status["shift"]["ward"],
            "handover_to": status["shift"]["handover_to"],
            "model": status["model"],
            "state": status["state"],
            "exit_reason": status["exit_reason"],
            "started_at": status["started_at"],
            "updated_at": status["updated_at"],
            "duration_s": run_end["duration_s"],
            "verify_ok": run_end["verify_ok"],
            "violations": run_end["violations"],
            "stopped_by": run_end["stopped_by"],
            "honoured_in": run_end["honoured_in"],
            "patients": run_end["patients"],
            "page_count": len(pages),
            "audit_records": len(audit),
        },
        "pages": pages,
        "counts": {
            "pages": len(pages),
            "readable": sum(1 for p in pages if p["readable"]),
            "refused": sum(1 for p in pages if not p["readable"]),
            "patients": len(blocks),
            "citations": len(cites),
            "invented": len(run_end["violations"]),
            "contradictions": len(summary["contradictions"]),
            "injections": len(summary["injections"]),
            "missing_fields": len(gaps["missing"]),
        },
        "citations_per_page": {str(k): v for k, v in sorted(per_page.items())},
        "patients": [
            {
                "bed": p["bed"], "name": p["name_as_written"],
                "problem": p["problem"], "page": p["page"], "pages": p["pages"],
                "confidence": p["confidence"], "refusals": p["refused"],
                "actions": [a["text"] for a in p["actions"]],
                "action_due": [a.get("due") for a in p["actions"]],
                "r": next((b["r"] for b in blocks if b["bed"] == p["bed"]), ""),
            }
            for p in summary["patients"]
        ],
        "sbar": [
            {"bed": b["bed"], "name": b["name"], "page": b["page"],
             "s": b["s"], "issues": b["issues"], "meds": b["meds"],
             "a": b["a"], "r": b["r"]}
            for b in blocks
        ],
        "gaps": gaps,
        "audit": audit_lines(audit),
        "scorecard": parse_scorecard(read(SCORECARD)),
        "kill_switch": parse_kill(read(README)),
        "health": health,
        "repo_url": "github.com/COSMICnoob80/shift-buddy-handover",
    }

    # The counts on screen must be derivable from the files they claim to come
    # from — refuse to write a snapshot that disagrees with the committed run.
    if snap["counts"]["citations"] != handoff_text.count("[p. "):
        raise SystemExit("citation count disagrees with handoff.md")
    if snap["counts"]["patients"] != status["patients"]:
        raise SystemExit("patient count disagrees with status.json")
    if len(audit) != 17:
        raise SystemExit(f"audit has {len(audit)} records, expected 17")
    for p in pages:
        if len(p["sha256"]) != 64:
            raise SystemExit(f"page {p['page']} sha256 is not 64 hex chars")

    OUT.write_text(json.dumps(snap, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()[:16]
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size} bytes, sha256:{digest})")
    print(f"  run {snap['run']['id']} · {snap['counts']}")
    print(f"  health {snap['health']['status']} {snap['health']['body']}")
    print(f"  kill switch {snap['kill_switch']['honoured_s']} s · "
          f"scorecard {snap['scorecard']['passed_label']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
