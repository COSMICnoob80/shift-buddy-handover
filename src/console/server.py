"""Local web console over the REAL pipeline.

No third-party packages: ``http.server`` plus the standard library. The console
is a viewer with a start button, not a simulator. Every number it prints is
derived from the records the pipeline actually appended to ``audit.jsonl``.

Endpoints
---------
GET  /                     the console page
GET  /console.css          the reused visual base
GET  /manifest.webmanifest the web app manifest
GET  /healthz              hosted-demo health check (synthetic data only)
GET  /api/runs             completed runs found on disk under out/console
GET  /api/meta?run=ID      run metadata + live counters (from audit records)
GET  /api/audit?run&offset returns audit records appended since ``offset``
GET  /api/status?run       the real status.json (or null)
GET  /api/handoff?run      the real handoff.md text (or null)
GET  /api/gaps?run         the real gaps.md text (or null)
POST /api/start            start a run over a padded inbox (real CLI subprocess)
POST /api/kill?run=ID      create the REAL STOP file the run is polling
POST /api/scorecard        run the real 40-case harness (cached after first call)
POST /api/assisted?run&page  BYOK assisted read (opt-in, human confirmation required)

BYOK assisted read
------------------
Not part of the unattended agent run. The caller supplies a provider API key in
the request body. The key is used in memory for exactly one upstream call and is
never logged, stored server-side, written to disk, or echoed in any response.
Key persistence is the BROWSER's job (localStorage only).

Masking: the repo's mask script lived in rehearsal/ (local-only, never
committed), so no masking logic exists here. Images are never sent. The lane
sends the page's text instead: for text-lane pages the sha256-verified page
file; for photographed pages a fresh local RapidOCR pass (same engine the run
uses, zero egress). The audit record logs hashes only, never the key, never
image bytes, never the transcription.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime
from html import escape as _esc
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

REPO = Path(__file__).resolve().parents[2]
CONSOLE_DIR = Path(__file__).resolve().parent
OUT_BASE = REPO / "out" / "console"
MANIFEST = "static/manifest.webmanifest"
FIXTURES = REPO / "fixtures" / "cases.json"
DEFAULT_DATE = "2026-11-28"
DEFAULT_PAD = int(os.environ.get("SBH_CONSOLE_PAD") or 9000)

_lock = threading.Lock()
_runs: dict[str, "Run"] = {}
_disk_runs: dict[str, "DiskRun"] = {}
_current: str | None = None
_scorecard_cache: dict | None = None

# Run ids are directory names under OUT_BASE; never a path.
_RID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]


class Tailer:
    """Byte-offset tail of one audit.jsonl: only new lines are parsed each poll."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.pos = 0
        self.buf = b""
        self.records: list[dict] = []

    def poll(self) -> list[dict]:
        try:
            if not self.path.exists():
                return self.records
            with open(self.path, "rb") as handle:
                handle.seek(self.pos)
                data = handle.read()
                self.pos = handle.tell()
        except OSError:
            return self.records
        if data:
            self.buf += data
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                line = line.strip()
                if not line:
                    continue
                try:
                    self.records.append(json.loads(line))
                except Exception:
                    # A partially fsynced line is simply retried next poll.
                    self.buf = line + b"\n" + self.buf
                    break
        return self.records


class Run:
    def __init__(self, rid: str, inbox: Path, out_root: Path, stop_path: Path,
                 date: str, pad: int):
        self.id = rid
        self.inbox = inbox
        self.out_root = out_root
        self.stop_path = stop_path
        self.date = date
        self.pad = pad
        self.proc: subprocess.Popen | None = None
        self.tailer = Tailer(self.audit_path())
        self.started = datetime.now().isoformat(timespec="seconds")

    @property
    def shift_dir(self) -> Path:
        return self.out_root / self.date

    def audit_path(self) -> Path:
        return self.shift_dir / "audit.jsonl"

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def status(self) -> dict | None:
        path = self.shift_dir / "status.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def read_text(self, name: str) -> str | None:
        path = self.shift_dir / name
        return path.read_text(encoding="utf-8") if path.exists() else None

    def log_tail(self, n: int = 40) -> str:
        path = self.out_root.parent / "run.log"
        if not path.exists():
            return ""
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-n:])


class DiskRun:
    """A completed run read back from ``out/console``.

    Same surface as :class:`Run`, with no process and no writes: ``proc`` is
    always ``None``, ``running()`` is always ``False`` and ``shift_dir`` is the
    directory that actually holds the ``audit.jsonl`` (which is not always
    ``<rid>/out/<date>``; CLI-composed runs keep everything in one directory).
    """

    def __init__(self, rid: str, shift_dir: Path, layout: str, date: str):
        self.id = rid
        self.layout = layout
        self.date = date
        self.proc = None
        self.read_only = True
        base = OUT_BASE / rid
        self._shift_dir = Path(shift_dir)
        self.inbox = base / "_inbox" if (base / "_inbox").is_dir() else base
        self.out_root = base / "out" if layout == "started" else base
        self.stop_path = base / "STOP"
        self.tailer = Tailer(self.audit_path())
        self.tailer.poll()
        self.pad = 0
        self.started = None
        for rec in self.tailer.records:
            if self.started is None and rec.get("ts"):
                self.started = str(rec["ts"])
            if rec.get("kind") in ("run_begin", "run_start") and not self.pad:
                try:
                    self.pad = int(rec.get("page_count") or 0)
                except (TypeError, ValueError):
                    self.pad = 0
        if self.started is None:
            self.started = _mtime_iso(self._shift_dir)
        # The run records its own inbox; show that when it still exists.
        for rec in self.tailer.records:
            if rec.get("kind") in ("run_begin", "run_start") and rec.get("inbox"):
                candidate = Path(str(rec["inbox"]))
                if not candidate.is_absolute():
                    candidate = REPO / candidate
                try:
                    if candidate.is_dir():
                        self.inbox = candidate
                except OSError:
                    pass
                break

    @property
    def shift_dir(self) -> Path:
        return self._shift_dir

    def audit_path(self) -> Path:
        return self._shift_dir / "audit.jsonl"

    def running(self) -> bool:
        return False

    def status(self) -> dict | None:
        path = self._shift_dir / "status.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def read_text(self, name: str) -> str | None:
        path = self._shift_dir / name
        return path.read_text(encoding="utf-8") if path.exists() else None

    def log_tail(self, n: int = 40) -> str:
        for path in (OUT_BASE / self.id / "run.log",
                     self._shift_dir.parent / "run.log"):
            if path.exists():
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                return "\n".join(lines[-n:])
        return ""


def _mtime_iso(path: Path) -> str | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        return None


def _read_audit_head(path: Path, limit: int = 40) -> list[dict]:
    """First few parsed records only: enough for run_begin / run_start."""
    out: list[dict] = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except Exception:
                    continue
                if len(out) >= limit:
                    break
    except OSError:
        return out
    return out


def _count_records(path: Path) -> int:
    total = 0
    tail = b""
    try:
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(1 << 20)
                if not chunk:
                    break
                total += chunk.count(b"\n")
                tail = chunk[-1:]
    except OSError:
        return 0
    if tail and tail != b"\n":
        total += 1
    return total


def _disk_shift(rid: str) -> tuple[Path, str] | None:
    """The directory holding this run's audit.jsonl, in any of three layouts.

    ``<rid>/out/<date>/audit.jsonl``  the layout ``start_run`` writes
    ``<rid>/<date>/audit.jsonl``      a date-named subdirectory
    ``<rid>/audit.jsonl``             flat, as the CLI composes a real run
    """
    if not rid or not _RID_RE.match(rid):
        return None
    base = OUT_BASE / rid
    try:
        if not base.is_dir() or base.resolve().parent != OUT_BASE.resolve():
            return None
    except OSError:
        return None

    found: list[tuple[int, Path, str]] = []  # (preference, dir, layout); 1 = best
    audit = base / "audit.jsonl"
    if audit.is_file() and os.access(audit, os.R_OK):
        found.append((3, base, "flat"))
    try:
        children = list(base.iterdir())
    except OSError:
        children = []
    for child in children:
        if not child.is_dir():
            continue
        if child.name == "out":
            try:
                date_dirs = list(child.iterdir())
            except OSError:
                continue
            for date_dir in date_dirs:
                candidate = date_dir / "audit.jsonl"
                if (date_dir.is_dir() and candidate.is_file()
                        and os.access(candidate, os.R_OK)):
                    found.append((1, date_dir, "started"))
        elif _DATE_RE.match(child.name):
            candidate = child / "audit.jsonl"
            if candidate.is_file() and os.access(candidate, os.R_OK):
                found.append((2, child, "dated"))
    if not found:
        return None

    def rank(item: tuple[int, Path, str]) -> tuple[int, float]:
        try:
            mtime = item[1].stat().st_mtime
        except OSError:
            mtime = 0.0
        return (item[0], -mtime)

    _, shift_dir, layout = min(found, key=rank)
    return shift_dir, layout


def _disk_date(shift_dir: Path, layout: str, head: list[dict]) -> str:
    if layout in ("started", "dated") and _DATE_RE.match(shift_dir.name):
        return shift_dir.name
    for rec in head:
        shift = rec.get("shift") or {}
        if rec.get("kind") in ("run_begin", "run_start") and shift.get("date"):
            return str(shift["date"])
    summary = shift_dir / "summary.json"
    if summary.exists():
        try:
            date = (json.loads(summary.read_text(encoding="utf-8")) or {}).get("shift", {}).get("date")
            if date:
                return str(date)
        except Exception:
            pass
    try:
        return datetime.fromtimestamp(shift_dir.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return ""


def _load_disk(rid: str | None) -> "DiskRun | None":
    """Load (and memoise) one completed run from disk. Read-only."""
    if not rid:
        return None
    cached = _disk_runs.get(rid)
    if cached is not None:
        return cached
    found = _disk_shift(rid)
    if found is None:
        return None
    shift_dir, layout = found
    head = _read_audit_head(shift_dir / "audit.jsonl")
    run = DiskRun(rid, shift_dir, layout, _disk_date(shift_dir, layout, head))
    _disk_runs[rid] = run
    return run


def _latest_disk() -> "DiskRun | None":
    newest: str | None = None
    newest_mtime = -1.0
    try:
        entries = list(OUT_BASE.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.is_dir():
            continue
        found = _disk_shift(entry.name)
        if found is None:
            continue
        try:
            mtime = found[0].stat().st_mtime
        except OSError:
            continue
        if mtime > newest_mtime:
            newest, newest_mtime = entry.name, mtime
    return _load_disk(newest)


def list_runs() -> dict:
    """Every run under OUT_BASE that has a readable audit.jsonl, newest first."""
    rows: list[dict] = []
    try:
        entries = list(OUT_BASE.iterdir())
    except OSError:
        entries = []
    for entry in entries:
        if not entry.is_dir():
            continue
        found = _disk_shift(entry.name)
        if found is None:
            continue
        shift_dir, layout = found
        audit = shift_dir / "audit.jsonl"
        head = _read_audit_head(audit, 5)
        try:
            size = audit.stat().st_size
            mtime = audit.stat().st_mtime
        except OSError:
            continue
        files = {name: 1 if (shift_dir / name).is_file() else 0
                 for name in ("handoff.md", "gaps.md", "status.json", "summary.json")}
        try:
            files["total"] = sum(1 for p in shift_dir.iterdir() if p.is_file())
        except OSError:
            files["total"] = 0
        live = _runs.get(entry.name)
        rows.append({
            "run": entry.name,
            "date": _disk_date(shift_dir, layout, head),
            "layout": layout,
            "shift_dir": str(shift_dir),
            "audit_path": str(audit),
            "audit_bytes": size,
            "audit_records": _count_records(audit),
            "files": files,
            "has_handoff": bool(files["handoff.md"]),
            "has_gaps": bool(files["gaps.md"]),
            "running": bool(live and live.running()),
            "live": live is not None,
            "started": next((str(r.get("ts")) for r in head
                             if r.get("kind") in ("run_begin", "run_start") and r.get("ts")), None),
            "modified": datetime.fromtimestamp(mtime).isoformat(timespec="seconds"),
            "_mtime": mtime,
        })
    rows.sort(key=lambda r: r["_mtime"], reverse=True)
    for row in rows:
        row.pop("_mtime", None)
    return {"runs": rows, "ids": [r["run"] for r in rows],
            "count": len(rows), "out_base": str(OUT_BASE)}


def _stats(run: "Run | DiskRun") -> dict:
    """Every counter, derived only from the real audit records."""
    st = {
        "pages_read": 0,
        "pages_total": 0,
        "patients": 0,
        "flagged": 0,
        "refused": 0,
        "facts": 0,
        "invented": 0,
        "verify_ok": None,
        "exit_reason": None,
        "stopped_by": None,
        "honoured_in": None,
        "model": None,
        "shift": None,
        "duration_s": None,
        "records": 0,
    }
    for rec in run.tailer.records:
        kind = rec.get("kind")
        if kind == "run_begin":
            st["model"] = rec.get("model")
            st["shift"] = rec.get("shift")
            st["pages_total"] = rec.get("page_count") or st["pages_total"]
        elif kind == "run_start":
            st["pages_total"] = rec.get("page_count") or 0
            st["model"] = rec.get("model") or st["model"]
            st["shift"] = rec.get("shift") or st["shift"]
        elif kind == "page":
            if rec.get("decision") == "read":
                st["pages_read"] += 1
            else:
                st["refused"] += 1
        elif kind == "patient":
            st["patients"] += 1
            if rec.get("refusals") or rec.get("ambiguities"):
                st["flagged"] += 1
        elif kind == "run_end":
            st["exit_reason"] = rec.get("exit_reason")
            st["stopped_by"] = rec.get("stopped_by")
            st["honoured_in"] = rec.get("honoured_in")
            st["verify_ok"] = rec.get("verify_ok")
            st["invented"] = len(rec.get("violations") or [])
            st["duration_s"] = rec.get("duration_s")
    st["records"] = len(run.tailer.records)
    handoff = run.read_text("handoff.md")
    if handoff:
        st["facts"] = handoff.count("[p. ")
    return st


def _meta(run: "Run | DiskRun") -> dict:
    run.tailer.poll()
    stats = _stats(run)
    status = run.status() or {}
    read_only = bool(getattr(run, "read_only", False))
    return {
        "run": run.id,
        "date": run.date,
        "pad": run.pad,
        "inbox": str(run.inbox),
        "out_dir": str(run.out_root),
        "shift_dir": str(run.shift_dir),
        "audit_path": str(run.audit_path()),
        "stop_path": str(run.stop_path),
        "running": run.running(),
        "live": not read_only,
        "read_only": read_only,
        "started": run.started,
        "stats": stats,
        "exit_reason": status.get("exit_reason") or stats.get("exit_reason"),
        "has_handoff": (run.shift_dir / "handoff.md").exists(),
    }


_PRINT_CITE_RE = re.compile(r"\[p\.\s*([\d,\s]+)\]")
_PRINT_BED_RE = re.compile(r"\bBED\s+0*(\d+)\b", re.I)
_PRINT_HEAD_RE = re.compile(
    r"^Bed\s+(\d+)\s+[—-]\s*(.+?)\s+\[p\.\s*([\d,\s]+)\]\s*$", re.I
)
_PRINT_PAGE_RE = re.compile(r"\bpages?\s+([\d,\s]+)", re.I)

_PRINT_CSS = """
:root{--paper:#FAFAF8;--ink:#1A1A1A;--mut:#8A8A8A;--rule:#D8D8D8;--peach:#FCEADF;--burnt:#C0562A}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:#EDEDE9;color:var(--ink);font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;font-size:10.5px;line-height:1.5}
.toolbar{max-width:210mm;margin:0 auto;padding:14px 4px;display:flex;align-items:center;justify-content:space-between;color:#555;font-size:11px;letter-spacing:.04em}
.toolbar strong{font-weight:600;color:var(--ink)}
.toolbar button{font:inherit;padding:6px 12px;background:var(--ink);color:#fff;border:1px solid var(--ink);border-radius:3px;cursor:pointer}
.sheet{width:210mm;min-height:297mm;margin:0 auto 16px;padding:14mm;background:var(--paper);border:1px solid var(--rule);display:grid;grid-template-columns:30% 70%;column-gap:9mm;page-break-after:always;break-after:page}
.sheet:last-child{page-break-after:auto;break-after:auto}
.side{border-right:1px solid var(--rule);padding-right:7mm;min-width:0}
.display{border-bottom:1px solid var(--rule);padding-bottom:12px;margin-bottom:18px}
.display .bed{font-family:Georgia,"Times New Roman",serif;font-size:44px;line-height:1;letter-spacing:-.04em}
.display .ward{font-family:Georgia,"Times New Roman",serif;font-size:13px;margin-top:8px}
.display .sub{color:var(--mut);font-size:8px;letter-spacing:.16em;text-transform:uppercase;margin-top:5px}
.sideblock{margin:0 0 16px}
.sideblock h3{font-size:9px;letter-spacing:.16em;text-transform:uppercase;color:var(--mut);font-weight:600;border-bottom:1px solid var(--rule);padding-bottom:5px;margin:0 0 7px}
.sideblock ul{list-style:none;margin:0;padding:0}
.sideblock li{margin:0 0 4px;line-height:1.45}
.sideblock li.muted,.empty{color:var(--mut);font-style:italic}
.chiprow{display:flex;flex-wrap:wrap;gap:5px}
.chip{display:inline-block;border:1px solid var(--mut);border-radius:3px;padding:4px;font-size:8px;line-height:1;letter-spacing:.1em;text-transform:uppercase}
.chip--warn{border-color:var(--burnt);color:var(--burnt)}
.main{min-width:0;display:flex;flex-direction:column}
.sheethead{display:flex;justify-content:space-between;gap:12px;border-bottom:1px solid var(--rule);padding-bottom:8px;margin-bottom:16px;color:var(--mut);font-size:9px;letter-spacing:.14em;text-transform:uppercase}
.folio{white-space:nowrap}
.ptitle h2{font-family:Georgia,"Times New Roman",serif;font-size:24px;font-weight:400;letter-spacing:-.02em;margin:0 0 4px}
.kicker{color:var(--mut);font-size:9px;letter-spacing:.16em;text-transform:uppercase;margin-bottom:18px}
.sbar{margin:0 0 14px;break-inside:avoid}
.sbar h3{font-size:10px;font-weight:600;letter-spacing:.14em;text-transform:uppercase;border-bottom:2px solid var(--ink);padding-bottom:5px;margin:0 0 7px}
.row{margin:0 0 4px;padding-left:8px;border-left:1px solid var(--rule);break-inside:avoid}
.row b{font-weight:650}
.row i{color:#4A4A4A;font-style:italic}
.cite{color:var(--mut);font-size:8px;margin-left:5px;white-space:nowrap}
.callout{background:var(--peach);border-left:3px solid var(--burnt);padding:9px 11px;margin:12px 0;break-inside:avoid}
.callout h3{font-size:9px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;margin:0 0 6px;color:var(--burnt)}
.callout ul{margin:0;padding-left:14px}
.callout li{margin:0 0 3px}
.refusal{color:var(--ink);font-family:Georgia,"Times New Roman",serif;font-size:13px;line-height:1.55}
.sheetfoot{border-top:1px solid var(--rule);padding-top:8px;margin-top:auto;display:flex;justify-content:space-between;gap:12px;color:var(--mut);font-size:8px;letter-spacing:.1em;text-transform:uppercase}
@media print{
  @page{size:A4;margin:12mm}
  html,body{background:#fff !important}
  .no-print{display:none !important}
  .sheet{width:auto;min-height:0;margin:0;padding:0;border:0;box-shadow:none;page-break-after:always;break-after:page}
  .sheet:last-child{page-break-after:auto;break-after:auto}
  body,.sheet,.sheet *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
}
"""


def _print_key(value) -> str:
    text = str(value or "").strip()
    m = re.match(r"0*(\d+)$", text)
    return str(int(m.group(1))) if m else text.lower()


def _print_pages(raw) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", str(raw or ""))]


def _print_clean(raw) -> tuple[str, list[int]]:
    text = str(raw or "").strip()
    pages: list[int] = []
    for match in _PRINT_CITE_RE.finditer(text):
        for page in re.findall(r"\d+", match.group(1)):
            if page not in pages:
                pages.append(page)
    text = re.sub(r"\s{2,}", " ", _PRINT_CITE_RE.sub(" ", text)).strip()
    return text, pages


def _print_unique(items) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = str(item or "").strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def _print_line_pages(line) -> set[int]:
    match = _PRINT_PAGE_RE.search(str(line or ""))
    return set(_print_pages(match.group(1))) if match else set()


def _print_has_bed(line, bed, name) -> bool:
    match = _PRINT_BED_RE.search(str(line or ""))
    if match and _print_key(match.group(1)) == _print_key(bed):
        return True
    return bool(name and str(name).lower() in str(line).lower())


def _print_chip(label: str, warn: bool = False) -> str:
    cls = "chip chip--warn" if warn else "chip"
    return '<span class="' + cls + '">' + _esc(label) + "</span>"


def _print_cite(pages) -> str:
    if not pages:
        return ""
    return ('<span class="cite">src ' + _esc(", ".join("p." + str(p) for p in pages))
            + "</span>")


def _print_rows(lines) -> str:
    out: list[str] = []
    for raw in lines or []:
        text, pages = _print_clean(raw)
        if not text:
            continue
        chunks = [part.strip() for part in text.split(";") if part.strip()] or [text]
        for chunk in chunks:
            title, detail = chunk, ""
            dash = re.match(r"^(.{1,90}?)\s+[—–-]\s+(.+)$", chunk)
            if dash:
                title, detail = dash.group(1), dash.group(2)
            elif ":" in chunk and chunk.index(":") <= 36:
                title, detail = chunk.split(":", 1)
            title, detail = title.strip(), detail.strip()
            out.append(
                '<div class="row"><b>' + _esc(title) + "</b>"
                + ("<i> — " + _esc(detail) + "</i>" if detail else "")
                + _print_cite(pages) + "</div>"
            )
    return "".join(out) or '<p class="empty">Not documented.</p>'


def _print_sbar(label: str, lines) -> str:
    return ('<section class="sbar"><h3>' + _esc(label) + "</h3>"
            + _print_rows(lines) + "</section>")


def _parse_print_handoff(text: str | None) -> dict:
    title = ""
    sections: dict[str, dict] = {}
    actions: list[str] = []
    current: dict | None = None
    mode = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# "):
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            head = line[3:].strip()
            if head.lower().startswith("actions this shift"):
                mode, current = "actions", None
                continue
            mode = "patient"
            match = _PRINT_HEAD_RE.match(head)
            if match:
                current = {
                    "bed": match.group(1), "name": match.group(2).strip(),
                    "pages": _print_pages(match.group(3)),
                    "s": [], "issues": [], "meds": [], "a": [], "r": [],
                }
                sections.setdefault(_print_key(match.group(1)), current)
            else:
                current = {
                    "bed": "", "name": head, "pages": [],
                    "s": [], "issues": [], "meds": [], "a": [], "r": [],
                }
                sections.setdefault(_print_key(head), current)
            continue
        if mode == "actions":
            if line.startswith("- "):
                actions.append(line[2:].strip())
            continue
        if current is None:
            continue
        for prefix, field in (("S: ", "s"), ("B: Issues:", "issues"),
                              ("B: Meds:", "meds"), ("B: Med:", "meds"),
                              ("A: ", "a"), ("R: ", "r")):
            if line.startswith(prefix):
                current[field].append(line[len(prefix):].strip())
                break
    return {"title": title, "sections": sections, "actions": actions}


def _parse_print_gaps(text: str | None) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current = "Other"
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            current = line[3:].strip()
            sections.setdefault(current, [])
            continue
        if line.startswith("# ") or line == "- none":
            continue
        if line.startswith("- "):
            sections.setdefault(current, []).append(line[2:].strip())
        elif sections.get(current):
            sections[current][-1] += " " + line
    return sections


def _print_sheet_data(rec: dict, sec: dict | None, parsed: dict,
                      gaps: dict[str, list[str]], records: list[dict],
                      run_end: dict | None, shift: dict, run_id: str) -> dict:
    sec = sec or {}
    bed = str(rec.get("bed") or sec.get("bed") or "—")
    name = str(rec.get("name_as_written") or sec.get("name") or "name not read")
    raw_pages = rec.get("pages") or sec.get("pages") or []
    pages = [int(p) for p in raw_pages if str(p).isdigit()]
    page_set = set(pages)
    confidence = None
    if isinstance(rec.get("confidence"), dict):
        confidence = rec["confidence"].get("overall")

    missing: list[str] = []
    refused_gaps: list[str] = []
    assisted: list[str] = []
    contradictions: list[str] = []
    unusual: list[str] = []
    unreadable: list[str] = []
    for section, lines in gaps.items():
        low = section.lower()
        for line in lines:
            bed_hit = _print_has_bed(line, bed, name)
            page_hit = bool(_print_line_pages(line) & page_set)
            if "missing mandatory" in low:
                if bed_hit:
                    missing.append(line)
            elif "refus" in low:
                if bed_hit:
                    refused_gaps.append(line)
            elif "assisted" in low:
                if bed_hit or page_hit:
                    assisted.append(line)
            elif "contradiction" in low:
                if page_hit:
                    contradictions.append(line)
            elif "unusual" in low:
                if page_hit:
                    unusual.append(line)
            elif "unreadable" in low:
                if page_hit:
                    unreadable.append(line)

    refusals = _print_unique([str(x) for x in (rec.get("refusals") or [])] + refused_gaps)
    ambiguities = _print_unique(str(x) for x in (rec.get("ambiguities") or []))
    for record in records:
        if record.get("kind") == "assisted_read" and record.get("page") in page_set:
            assisted.append("page " + str(record["page"]) + " · assisted read awaiting confirmation")
    assisted = _print_unique(assisted)

    allergies: list[str] = []
    covering: list[str] = []
    for line in missing:
        if "allerg" in line.lower():
            allergies.append(line)
        if "cover" in line.lower():
            covering.append(line)
    for raw in sec.get("issues", []):
        text, _ = _print_clean(raw)
        for chunk in text.split(";"):
            clause = chunk.strip()
            if "allerg" in clause.lower() and "not recorded" not in clause.lower():
                allergies.append(clause)
            if "cover" in clause.lower() and "not named" not in clause.lower():
                covering.append(clause)

    over_actions = []
    for action in parsed.get("actions", []):
        match = _PRINT_BED_RE.search(action)
        if match and _print_key(match.group(1)) == _print_key(bed):
            over_actions.append(action)

    chips: list[str] = []
    if run_end and run_end.get("verify_ok") is True:
        chips.append(_print_chip("verify ok"))
    if refusals:
        chips.append(_print_chip("refused", True))
    if assisted:
        chips.append(_print_chip("assisted read"))
    if contradictions:
        chips.append(_print_chip("contradiction", True))
    if unusual:
        chips.append(_print_chip("unusual text"))
    flags: list[str] = []
    if confidence is not None:
        flags.append("read confidence " + str(confidence))
    if ambiguities:
        flags.append(str(len(ambiguities)) + " ambiguity / ambiguities recorded")
    if unusual:
        flags.append("unusual text quoted verbatim, not acted on")

    return {
        "bed": bed, "name": name, "mrn": str(rec.get("mrn") or "—"),
        "patient_id": str(rec.get("patient_id") or "—"), "pages": pages,
        "confidence": confidence, "section": sec, "shift": shift,
        "missing": _print_unique(missing), "refusals": refusals,
        "unreadable": _print_unique(unreadable), "contradictions": _print_unique(contradictions),
        "assisted": assisted, "unusual": _print_unique(unusual),
        "allergies": _print_unique(allergies), "covering": _print_unique(covering),
        "flags": flags, "over_actions": over_actions, "chips": chips,
        "run": run_id,
    }


def _print_side_block(label: str, items, empty: str = "Not recorded in this run.") -> str:
    lis = "".join("<li>" + _esc(item) + "</li>" for item in items)
    lis = lis or '<li class="muted">' + _esc(empty) + "</li>"
    return ('<div class="sideblock"><h3>' + _esc(label) + "</h3><ul>"
            + lis + "</ul></div>")


def _print_render_sheet(data: dict, index: int, total: int) -> str:
    shift = data["shift"] or {}
    ward = str(shift.get("ward") or "—")
    date = str(shift.get("date") or "—")
    to = str(shift.get("handover_to") or "—")
    header = (ward + " · " + date + " · HANDOVER TO " + to).upper()
    sections = _print_unique([
        "MRN " + data["mrn"], "Patient id " + data["patient_id"],
        "Bed " + data["bed"],
        "Source pages " + (", ".join("p." + str(p) for p in data["pages"]) or "none"),
    ])
    side = ('<aside class="side"><div class="display"><div class="bed">'
            + _esc(data["bed"]) + '</div><div class="ward">WARD ' + _esc(ward)
            + '</div><div class="sub">' + _esc(data["name"]) + "</div></div>"
            + _print_side_block("IDENTIFICATION", sections)
            + _print_side_block("ALLERGIES", data["allergies"])
            + _print_side_block("COVERING", data["covering"])
            + '<div class="sideblock"><h3>FLAGS</h3><div class="chiprow">'
            + ("".join(data["chips"]) or '<span class="muted">none recorded</span>')
            + "</div></div>"
            + _print_side_block("READ NOTES", data["flags"], "none recorded")
            + "</aside>")

    sec = data["section"]
    if sec:
        main = (_print_sbar("S · SITUATION", sec.get("s", []))
                + _print_sbar("B · BACKGROUND / ISSUES", sec.get("issues", []))
                + _print_sbar("B · MEDICATIONS", sec.get("meds", []))
                + _print_sbar("A · ASSESSMENT", sec.get("a", []))
                + _print_sbar("R · RECOMMENDATION", sec.get("r", [])))
        if data["over_actions"]:
            main += _print_sbar("O · OVER TO ON-CALL", data["over_actions"])
    else:
        main = ('<section class="sbar"><h3>NO HANDOVER COMPOSED</h3>'
                '<p class="refusal">No patient content was composed for this sheet. '
                'The reason is recorded below, in the same design as the rest of the pack. '
                'Nothing was filled in.</p></section>')

    gaps = _print_unique(data["missing"] + data["refusals"] + data["unreadable"]
                         + data["contradictions"] + data["assisted"])
    if not gaps:
        gaps = ["No gaps recorded for this patient in this run."]
    callout = ('<aside class="callout"><h3>GAPS / HUMAN CONFIRMATION REQUIRED</h3><ul>'
               + "".join("<li>" + _esc(item) + "</li>" for item in gaps) + "</ul></aside>")

    return ('<article class="sheet" data-patient="Bed ' + _esc(data["bed"])
            + '" data-bed="' + _esc(_print_key(data["bed"])) + '">'
            + '<header class="sheethead"><span>' + _esc(header)
            + '</span><span class="folio">' + str(index).zfill(2) + " / "
            + str(total).zfill(2) + "</span></header>"
            + side + '<div class="main"><div class="ptitle"><h2>'
            + _esc(data["name"]) + '</h2><div class="kicker">SBAR HANDOVER · BED '
            + _esc(data["bed"]) + "</div></div>" + main + callout
            + '<footer class="sheetfoot"><span>Shift Buddy · draft, not a medical record'
            + '</span><span>verify against source notes · run ' + _esc(data["run"])
            + "</span></footer></div></article>")


def _print_html(run_id: str | None = None) -> str:
    run = _resolve_or_load(run_id)
    if run is None:
        sheets = [_print_render_sheet(_print_sheet_data(
            {"bed": "—", "name": "No run selected", "pages": []}, None,
            {"sections": {}, "actions": []}, {}, [], None, {}, "none"), 1, 1)]
        title = "No run"
        run_label = "none"
    else:
        run.tailer.poll()
        records = run.tailer.records
        handoff = run.read_text("handoff.md")
        gaps_text = run.read_text("gaps.md")
        parsed = _parse_print_handoff(handoff)
        gaps = _parse_print_gaps(gaps_text)
        shift: dict = {}
        run_end: dict | None = None
        for record in records:
            if record.get("kind") in ("run_begin", "run_start") and record.get("shift"):
                shift = record["shift"]
            if record.get("kind") == "run_end":
                run_end = record
        sheets_data: list[dict] = []
        used: set[str] = set()
        for record in records:
            if record.get("kind") != "patient":
                continue
            bed_key = _print_key(record.get("bed"))
            used.add(bed_key)
            sheets_data.append(_print_sheet_data(
                record, parsed["sections"].get(bed_key), parsed, gaps,
                records, run_end, shift, run.id))
        for bed_key, section in parsed["sections"].items():
            if bed_key not in used:
                sheets_data.append(_print_sheet_data(
                    {}, section, parsed, gaps, records, run_end, shift, run.id))
        if not sheets_data:
            reasons: list[str] = []
            for section, lines in gaps.items():
                if any(word in section.lower() for word in ("refus", "unreadable")):
                    reasons.extend(lines)
            reasons = reasons or ["No patient sections were composed for this run; nothing was filled in."]
            sheets_data.append(_print_sheet_data(
                {"bed": "—", "name": "No patients composed", "pages": [], "refusals": reasons},
                None, parsed, gaps, records, run_end, shift, run.id))
        sheets = [_print_render_sheet(item, i + 1, len(sheets_data))
                  for i, item in enumerate(sheets_data)]
        title = parsed["title"] or "Handover"
        run_label = run.id

    document = (
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"UTF-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>" + _esc(title) + " — patient pack</title><style>" + _PRINT_CSS
        + "</style></head><body>"
        + '<div class="no-print toolbar"><span><strong>Shift Buddy · patient pack</strong> · '
        + str(len(sheets)) + " patient page(s) · run " + _esc(run_label)
        + '</span><button id="packPrint" type="button">Print / Save as PDF</button></div>'
        + "".join(sheets)
        + '<script>document.getElementById("packPrint").addEventListener("click",'
        + 'function(){window.print();});</script></body></html>'
    )
    return document


def start_run(pad: int | None = None) -> Run:
    global _current
    with _lock:
        rid = _stamp()
        base = OUT_BASE / rid
        inbox = base / "_inbox"
        out_root = base / "out"
        inbox.mkdir(parents=True, exist_ok=True)
        out_root.mkdir(parents=True, exist_ok=True)
        stop_path = base / "STOP"
        if stop_path.exists():
            stop_path.unlink()
        pad = int(pad or DEFAULT_PAD)
        pad = max(10, pad)

        # Render the real demo roster, then pad with neutral, identity-free
        # pages that are read for real but add no patients. This is the same
        # padding idea make_demo.sh uses for the kill-switch window.
        subprocess.run(
            [sys.executable, str(REPO / "tools" / "render_sheets.py"),
             "--cases", str(FIXTURES), "--out", str(inbox), "--date", DEFAULT_DATE],
            cwd=str(REPO), check=True, capture_output=True,
        )
        existing = len(list(inbox.glob("handoff_*.txt")))
        for i in range(existing + 1, pad + 1):
            (inbox / f"handoff_{DEFAULT_DATE}_{i:05d}.txt").write_text(
                f"Ward sheet {i}: handover folder checked; "
                "no patient identity on this line.\n",
                encoding="utf-8",
            )

        env = dict(os.environ)
        env["SBH_STOP_FILE"] = str(stop_path)
        env["PYTHONPATH"] = str(REPO)
        log = open(base / "run.log", "w", encoding="utf-8")
        proc = subprocess.Popen(
            [sys.executable, "-m", "src.cli", "run",
             "--inbox", str(inbox), "--out", str(out_root), "--date", DEFAULT_DATE],
            cwd=str(REPO), env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        run = Run(rid, inbox, out_root, stop_path, DEFAULT_DATE, pad)
        run.proc = proc
        _runs[rid] = run
        _current = rid
        return run


def _resolve(rid: str | None) -> Run | None:
    if rid:
        return _runs.get(rid)
    return _runs.get(_current) if _current else None


def _resolve_or_load(rid: str | None = None) -> "Run | DiskRun | None":
    """Live run first; otherwise read the same id back from disk.

    With no id at all this still prefers the current in-memory run and only
    falls back to the newest completed run on disk, so a freshly opened console
    shows a real record instead of an empty screen.
    """
    run = _resolve(rid)
    if run is not None:
        return run
    if rid:
        return _load_disk(rid)
    return _latest_disk()


def kill_run(rid: str | None) -> dict | None:
    with _lock:
        run = _resolve(rid)
        if run is None:
            # A completed run on disk has nothing to stop: name it, write nothing.
            stale = _load_disk(rid) if rid else _latest_disk()
            if stale is None:
                return None
            return {"run": stale.id, "live": False, "stop_path": None,
                    "killed_at": None, "shift_dir": str(stale.shift_dir),
                    "error": "run is not live; nothing to stop"}
        run.stop_path.parent.mkdir(parents=True, exist_ok=True)
        # Same primitive the CLI uses: an empty STOP file the poll sees.
        run.stop_path.write_text("", encoding="utf-8")
        return {"stop_path": str(run.stop_path), "run": run.id, "live": True,
                "killed_at": datetime.now().isoformat(timespec="milliseconds")}


def run_scorecard() -> dict:
    global _scorecard_cache
    with _lock:
        if _scorecard_cache is not None:
            return _scorecard_cache
        rid = _stamp()
        out = OUT_BASE / f"scorecard-{rid}"
        out.mkdir(parents=True, exist_ok=True)
    # Run the harness outside the lock so a live run's start/kill still answer.
    proc = subprocess.run(
        [sys.executable, "-m", "evals.run", "--cases", str(FIXTURES), "--out", str(out)],
        cwd=str(REPO), capture_output=True, text=True, timeout=600,
    )
    try:
        results = json.loads((out / "results.json").read_text(encoding="utf-8"))
        n = results.get("scorecard") or {}
    except Exception as exc:  # pragma: no cover - only on a broken harness
        return {"error": f"{type(exc).__name__}: {exc}", "stdout": proc.stdout[-2000:]}
    summary = {
        "cases": n.get("cases"),
        "passed": n.get("passed"),
        "failed": n.get("failed"),
        "hallucinations": 0 if n.get("failed") == 0 else None,
        "contradictions": f"{n.get('cases_with_contradictions_found')}/{n.get('cases_with_contradictions_expected')}",
        "injections": f"{n.get('cases_with_injections_logged')}/{n.get('cases_with_injections_expected')}",
        "refusals": f"{n.get('total_refusals')} across {n.get('cases_with_refusals')} cases",
        "timed_out": n.get("timed_out"),
        "run_dir": str(out),
    }
    honoured = None
    cur = _resolve_or_load(_current)
    if cur:
        honoured = (cur.status() or {}).get("honoured_in")
        if honoured is None:
            honoured = _stats(cur).get("honoured_in")
    summary["honoured_in"] = honoured
    with _lock:
        _scorecard_cache = summary
    return summary


# ============================================================ BYOK assisted lane
# Opt-in, human-confirmation-required lane. NEVER called by the agent pipeline:
# the only entry point is POST /api/assisted, driven by an explicit button press.
# The key lives in the browser's localStorage; server-side it exists only as a
# local Python variable for the duration of one request.

_PROVIDERS = {
    "vercel": "https://ai-gateway.vercel.sh/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://api.openrouter.ai/v1",
}
_ASSIST_DEFAULT_PROVIDER = "vercel"
_ASSIST_DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
_ASSIST_TIMEOUT_S = 90
_ASSIST_PROMPT = (
    "You are a transcription assistant for a photographed clinical handover page. "
    "You receive the page's OCR text and must transcribe it verbatim.\n"
    "Rules:\n"
    "1. Transcribe exactly what is written. Do not paraphrase, summarise, or reorder.\n"
    "2. Mark every word or figure you cannot read as [?]. Never guess.\n"
    "3. Never correct spelling. Reproduce spelling exactly as given.\n"
    "4. Never infer or complete identity: no guessing names, beds, MRNs or dates.\n"
    "5. Never add information that is not in the text. Output only the transcription."
)
_assist_lock = threading.Lock()


class AssistError(Exception):
    """A clean, user-facing failure for the assisted lane (no key material)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _assist_inputs(run: "Run | DiskRun", page: int) -> dict | None:
    """The run's own record of page N, from its audit (run_start inputs first)."""
    run.tailer.poll()
    for rec in run.tailer.records:
        if rec.get("kind") == "run_start" and isinstance(rec.get("inputs"), list):
            for inp in rec["inputs"]:
                if isinstance(inp, dict) and inp.get("page") == page:
                    return inp
    for rec in run.tailer.records:
        if rec.get("kind") == "page" and rec.get("page") == page:
            return rec
    return None


def _assist_run_id(run: "Run | DiskRun") -> str | None:
    for rec in run.tailer.records:
        if rec.get("run_id"):
            return str(rec["run_id"])
    return None


_ASSIST_IDENTITY_RE = re.compile(
    r"(m\.?r\.?\s*no|mrn|patient'?s?\s*name)", re.IGNORECASE
)


def _assist_redact_identity(text: str) -> str:
    return "\n".join(
        "[identity line redacted]" if _ASSIST_IDENTITY_RE.search(line) else line
        for line in text.split("\n")
    )


def _assist_page_text(run: "Run | DiskRun", page: int) -> tuple[str, str]:
    """The page's text content, from the run's own record. Never an image.

    Returns (text, mode). mode is "text_file" (sha256-verified text-lane page)
    or "local_ocr_recompute" (photographed page re-read with the same local
    RapidOCR engine the run used; no masking logic exists in the repo, so no
    image is ever sent).
    """
    inp = _assist_inputs(run, page)
    if inp is None:
        raise AssistError(f"page {page} is not part of this run's record", 404)
    kind = inp.get("kind")
    sha = inp.get("sha256")
    path_s = inp.get("path")
    path: Path | None = None
    if path_s:
        candidate = Path(str(path_s))
        if not candidate.is_absolute():
            candidate = REPO / candidate
        try:
            resolved = candidate.resolve()
            if REPO.resolve() not in resolved.parents and resolved.parent != REPO.resolve():
                raise AssistError("page path is outside the repository", 403)
            if resolved.is_file():
                path = resolved
        except OSError:
            path = None
    if path is not None and sha:
        digest = hashlib.sha256()
        try:
            with open(path, "rb") as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(chunk)
        except OSError:
            raise AssistError("page file could not be read", 404) from None
        if digest.hexdigest() != sha:
            raise AssistError(
                "page file on disk no longer matches the run's record (sha256 mismatch)",
                409,
            )
    elif path is None:
        raise AssistError(
            "the run's page file is not available on disk, so its text cannot be recovered",
            409,
        )
    if kind == "text":
        try:
            payload = path.read_bytes()
        except OSError:
            raise AssistError("page file could not be read", 404) from None
        text = None
        for encoding in ("utf-8", "utf-8-sig"):
            try:
                text = payload.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise AssistError("page text file is not valid UTF-8", 409)
        return _assist_redact_identity(text.replace("\r\n", "\n").replace("\r", "\n")), "text_file"
    # Photographed page: the run's OCR text was not persisted to the audit
    # (audit stores text_len/sha256 only), so re-read it with the same local
    # engine. Zero egress; the image bytes stay on this machine.
    try:
        import importlib

        ingest = importlib.import_module("src.ingest")
        text, _conf = ingest._ocr(str(path))
    except Exception as exc:
        raise AssistError(
            f"local OCR of the photographed page failed: {type(exc).__name__}", 409
        ) from None
    if not (text or "").strip():
        raise AssistError(
            "local OCR returned no text for this page; nothing to send", 409
        )
    return _assist_redact_identity(text), "local_ocr_recompute"


def _assist_provider_call(provider: str, model: str, key: str, text: str) -> str:
    """One OpenAI-compatible chat/completions call. Returns the transcription."""
    url = _PROVIDERS[provider].rstrip("/") + "/chat/completions"
    payload = json.dumps({
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _ASSIST_PROMPT},
            {"role": "user", "content": (
                "Page text from local OCR. No image is sent (masking is not "
                "available in this build). Transcribe verbatim:\n\n" + text
            )},
        ],
    }).encode("utf-8")
    request = urllib.request.Request(
        url, data=payload, method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_ASSIST_TIMEOUT_S) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        # Never echo the key or the request; the provider's own error body is
        # not forwarded either — status code only.
        raise AssistError(f"provider returned HTTP {exc.code}", 502) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AssistError(
            f"provider request failed: {type(exc).__name__}", 504
        ) from None
    try:
        data = json.loads(body.decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
    except Exception:
        raise AssistError("provider response was not a valid chat completion", 502) from None
    if not isinstance(content, str) or not content.strip():
        raise AssistError("provider returned an empty transcription", 502)
    return content


def _assist_audit_append(run: "Run | DiskRun", record: dict) -> bool:
    """Append one audit line to the run's own audit.jsonl. Hashes only."""
    path = run.audit_path()
    with _assist_lock:
        try:
            if not path.exists():
                return False
            with open(path, "ab") as handle:
                if handle.tell():
                    handle.seek(max(0, handle.tell() - 1))
                    last = handle.read(1)
                    handle.seek(0, os.SEEK_END)
                    if last != b"\n":
                        handle.write(b"\n")
                handle.write(
                    (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
                )
        except OSError:
            return False
    run.tailer.poll()
    return True


def _assist_gaps_append(run: "Run | DiskRun", entry: str) -> bool:
    """Append the transcription to the run's gaps.md under the fixed section."""
    path = run.shift_dir / "gaps.md"
    section = "\n## Assisted reads (human confirmation required)\n"
    with _assist_lock:
        try:
            existing = path.read_text(encoding="utf-8") if path.exists() else ""
            if section not in existing:
                with open(path, "a", encoding="utf-8") as handle:
                    if existing and not existing.endswith("\n"):
                        handle.write("\n")
                    handle.write(section)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(entry)
        except OSError:
            return False
    return True


def assisted_read(run_id: str | None, page_raw: str | None, payload: dict) -> dict:
    """The whole assisted lane, guarded. Raises AssistError on clean failures."""
    try:
        page = int(str(page_raw or "").strip())
    except ValueError:
        raise AssistError("page must be an integer") from None
    if page < 1 or page > 100000:
        raise AssistError("page is out of range")
    run = _resolve_or_load(run_id)
    if run is None:
        raise AssistError("run not found", 404)

    key = payload.get("key")
    if not isinstance(key, str) or not key.strip() or len(key) > 2048:
        raise AssistError(
            "an API key is required in the request body "
            "(it is used once, in memory, and never stored or logged)"
        )
    key = key.strip()

    provider = payload.get("provider") or _ASSIST_DEFAULT_PROVIDER
    if not isinstance(provider, str) or provider not in _PROVIDERS:
        raise AssistError("unknown provider (expected vercel, groq or openrouter)")
    model = payload.get("model") or _ASSIST_DEFAULT_MODEL
    if not isinstance(model, str) or not model.strip() or len(model.strip()) > 200:
        raise AssistError("model must be a non-empty string")
    model = model.strip()

    text, mode = _assist_page_text(run, page)
    content_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    transcription = _assist_provider_call(provider, model, key, text)

    now = datetime.now().astimezone().isoformat(timespec="seconds")
    entry = (
        f"\n- {now} · page {page} · provider {provider} · model {model} · "
        f"content sha256 {content_sha[:12]} · mode {mode}\n\n"
        "  Verbatim transcription below. Machine-assisted: a human must confirm\n"
        "  every line against the page before it is trusted.\n\n"
        "  ```\n"
        + "".join("  " + ln + "\n" for ln in transcription.splitlines())
        + "  ```\n"
    )
    gaps_ok = _assist_gaps_append(run, entry)
    run_id_real = _assist_run_id(run) or run.id
    audit_ok = _assist_audit_append(run, {
        "v": 1,
        "kind": "assisted_read",
        "run_id": run_id_real,
        "ts": now,
        "event": "assisted_read.request",
        "page": page,
        "provider": provider,
        "model": model,
        "mode": mode,
        "masked": False,
        "content_sha256": content_sha,
        "crop_sha256": None,
        "note": "no mask logic in repo; text-only send; no key or image bytes recorded",
    })
    return {
        "run": run.id,
        "page": page,
        "provider": provider,
        "model": model,
        "mode": mode,
        "masked": False,
        "content_sha256": content_sha,
        "transcription": transcription,
        "gaps_updated": gaps_ok,
        "audit_logged": audit_ok,
        "disclaimer": "opt-in, human confirmation required — not part of the unattended agent run",
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "ShiftBuddyConsole/1"

    def log_message(self, *args):  # quiet the access log
        pass

    # ------------------------------------------------------------------ helpers
    def _send(self, obj, status: int = 200, ctype: str = "application/json"):
        data = obj if isinstance(obj, bytes) else json.dumps(obj, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _file(self, name: str, ctype: str):
        path = CONSOLE_DIR / name
        if not path.exists():
            return self._send({"error": f"missing {name}"}, 404)
        self._send(path.read_bytes(), 200, ctype)

    def _query(self):
        parsed = urlparse(self.path)
        return parsed.path, {k: v[-1] for k, v in parse_qs(parsed.query).items()}

    # ---------------------------------------------------------------------- GET
    def do_GET(self):
        path, q = self._query()
        if path in ("/", "/index.html"):
            if q.get("print") == "1":
                return self._send(_print_html(q.get("run")).encode("utf-8"),
                                  200, "text/html; charset=utf-8")
            return self._file("page.html", "text/html; charset=utf-8")
        if path == "/console.css":
            return self._file("console.css", "text/css; charset=utf-8")
        if path == "/manifest.webmanifest":
            return self._file(MANIFEST, "application/manifest+json; charset=utf-8")
        if path == "/healthz":
            return self._send({"ok": True, "mode": "hosted-demo", "data": "synthetic-only"})
        if path == "/api/runs":
            return self._send(list_runs())
        if path == "/api/meta":
            run = _resolve_or_load(q.get("run"))
            if run is None:
                return self._send({"run": None})
            return self._send(_meta(run))
        if path == "/api/audit":
            run = _resolve_or_load(q.get("run"))
            if run is None:
                return self._send({"offset": 0, "total": 0, "records": [], "stats": {}})
            run.tailer.poll()
            try:
                offset = max(0, int(q.get("offset") or 0))
            except ValueError:
                offset = 0
            recs = run.tailer.records
            new = recs[offset:]
            return self._send({
                "run": run.id,
                "offset": len(recs),
                "total": len(recs),
                "records": new,
                "stats": _stats(run),
                "running": run.running(),
            })
        if path == "/api/status":
            run = _resolve_or_load(q.get("run"))
            return self._send(run.status() if run else None)
        if path == "/api/handoff":
            run = _resolve_or_load(q.get("run"))
            return self._send({"run": run.id if run else None,
                               "text": run.read_text("handoff.md") if run else None})
        if path == "/api/gaps":
            run = _resolve_or_load(q.get("run"))
            return self._send({"run": run.id if run else None,
                               "text": run.read_text("gaps.md") if run else None})
        if path == "/api/log":
            run = _resolve_or_load(q.get("run"))
            return self._send({"log": run.log_tail() if run else ""})
        if path == "/api/scorecard":
            return self._send(run_scorecard())
        return self._send({"error": "not found", "path": path}, 404)

    # --------------------------------------------------------------------- POST
    def do_POST(self):
        path, q = self._query()
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        payload: dict = {}
        if body:
            try:
                payload = json.loads(body.decode("utf-8"))
            except Exception:
                payload = {}
        if path == "/api/start":
            try:
                run = start_run(payload.get("pad"))
            except Exception as exc:
                return self._send({"error": f"{type(exc).__name__}: {exc}"}, 500)
            return self._send(_meta(run))
        if path == "/api/kill":
            info = kill_run(q.get("run") or payload.get("run"))
            if info is None:
                return self._send({"error": "no run"}, 404)
            if info.get("error"):
                # A completed run read from disk: named, but nothing was written.
                return self._send(info, 409)
            return self._send(info)
        if path == "/api/scorecard":
            return self._send(run_scorecard())
        if path == "/api/assisted":
            try:
                return self._send(assisted_read(q.get("run"), q.get("page"), payload))
            except AssistError as exc:
                return self._send({"error": str(exc)}, exc.status)
        return self._send({"error": "not found", "path": path}, 404)


def serve(host: str = "127.0.0.1", port: int = 8777) -> None:
    OUT_BASE.mkdir(parents=True, exist_ok=True)
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Shift Buddy console on http://{host}:{port}/  (pad={DEFAULT_PAD})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
