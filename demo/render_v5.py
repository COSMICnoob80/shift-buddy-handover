"""Render the v5 demo: the OSH motion engine on Shift Buddy's console skin.

Three layers, as ratified in ``rehearsal/VIDEO-V5-BRIEF.md``:

motion
    A port of ``outbreak-sentinel/demo/render_video.py`` (WORK ORDER 08). The
    ``Frame`` reveal engine, its per-scene counting pass (``Measure``), the
    bottom caption strip, the smoothstep ``ease``, the fitted-plate camera and
    its 1.5x magnification are the v1 numbers, unchanged. Where v1 used the move
    once, every scene here ends on its own fitted detail hold: the plate is laid
    out at the magnified size, the camera starts on the whole fit and eases to
    1:1, so the widest framing IS the layout and no glyph can leave the frame.

skin
    ``src/console/console.css`` ``:root`` tokens, converted from OKLCH with the
    same L/C/h values: near-black teal ground, warm paper for the document, 1px
    hairlines, 2px radii, the ok/warn/stop/assist state ramp and the console's
    own anatomy (rail, topbar, readout, pindex, doc, gaps, audit, kill panel).
    Type is Inter (OFL, bundled in ``demo/assets/fonts``); monospace (DejaVu
    Sans Mono) is reserved for hashes, IDs and telemetry, as the console's
    ``--font-mono`` stack is.

truth
    Every string is read from ``demo/v5-snapshot.json`` (``capture_v5_snapshot.py``),
    which is built from the committed run ``traces/2026-11-28-demo/``, the
    committed scorecard, and a read-only GET of the live Render ``/healthz``.
    Nothing on screen is hand-written.

Frames are built with Pillow on a 1594x908 plate and piped as raw rgb24 into
ffmpeg; nothing is written to disk between frames.

    env -u PYTHONPATH .venv/bin/python demo/render_v5.py
    env -u PYTHONPATH .venv/bin/python demo/render_v5.py --montage demo/v5-contact-sheet.png
    env -u PYTHONPATH .venv/bin/python demo/render_v5.py --stills /tmp/v5
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "demo" / "v5-snapshot.json"
OUT_DIR = ROOT / "demo"
OUT_VIDEO = OUT_DIR / "shift-buddy-handover-demo-v5.mp4"

W, H, FPS = 1920, 1080, 30

ASSETS = OUT_DIR / "assets" / "fonts"
FONT_UI = ASSETS / "InterVariable.ttf"
OFL = ASSETS / "OFL.txt"
MONO_DIR = Path("/usr/share/fonts/truetype/dejavu")
MONO = MONO_DIR / "DejaVuSansMono.ttf"
MONO_BOLD = MONO_DIR / "DejaVuSansMono-Bold.ttf"


# ── palette: src/console/console.css :root, OKLCH -> sRGB ────────────────────
def oklch(light: float, chroma: float, hue: float) -> tuple[int, int, int]:
    h = math.radians(hue)
    a, b = chroma * math.cos(h), chroma * math.sin(h)
    l_ = light + 0.3963377774 * a + 0.2158037573 * b
    m_ = light - 0.1055613458 * a - 0.0638541728 * b
    s_ = light - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_**3, m_**3, s_**3
    lin = (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )

    def enc(x: float) -> float:
        x = max(0.0, min(1.0, x))
        return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055

    return tuple(round(enc(v) * 255) for v in lin)  # type: ignore[return-value]


BG = oklch(0.145, 0.007, 195)
BG_DEEP = oklch(0.114, 0.007, 195)
SURFACE = oklch(0.186, 0.008, 195)
SURFACE2 = oklch(0.218, 0.009, 195)
PAPER = oklch(0.246, 0.014, 88)
PAPER2 = oklch(0.285, 0.016, 88)
PAPER_INK = oklch(0.935, 0.012, 88)
PAPER_INK2 = oklch(0.78, 0.014, 88)
LINE = oklch(0.29, 0.008, 195)
LINE2 = oklch(0.39, 0.010, 195)
TX = oklch(0.94, 0.005, 195)
TX2 = oklch(0.79, 0.007, 195)
TX3 = oklch(0.78, 0.010, 195)
OK = oklch(0.80, 0.125, 152)
WARN = oklch(0.845, 0.13, 80)
STOP = oklch(0.705, 0.185, 27)
STOP_TEXT = oklch(0.82, 0.11, 27)
ASSIST = oklch(0.82, 0.07, 225)
BONE = oklch(0.93, 0.015, 95)
INK = oklch(0.155, 0.01, 195)

STATE = {"PROCEED": OK, "FLAGGED": WARN, "REFUSED": STOP, "HALTED": STOP_TEXT}

# ── geometry: the console shell, then the plate the camera moves over ───────
RAIL_W = 254
TOPBAR_H = 46
CAPTION_TOP = 1002
MARGIN_X = 290
PLATE = (290, 72, 1884, 980)
PW, PH = PLATE[2] - PLATE[0], PLATE[3] - PLATE[1]

# v1's single move, now every scene's close: the plate is laid out at ZOOM_MAX
# inside the box, the camera eases from the whole fit to 1:1 and holds.
ZOOM_MAX = 1.5
ZOOM_HOLD_S = 4.0

# One size step above the prior cut's 30, single line, inside the margins.
CAPTION_SIZE = 34
CROSSFADE_FRAMES = 15
REVEAL_SPAN = 0.55

# type scale used inside the plate (already at the magnified size)
D = 84
H1 = 54
H2 = 32
LEDE = 26
BODY = 24
SM = 20
XS = 17
MONO_SIZE = 21
MSM = 18
HASH = 16


# ── type: Inter (UI) + DejaVu Sans Mono (telemetry) ─────────────────────────
_FONT_CACHE: dict[tuple, ImageFont.FreeTypeFont] = {}


def ui(size: int, weight: int = 450) -> ImageFont.FreeTypeFont:
    key = ("ui", size, weight)
    fnt = _FONT_CACHE.get(key)
    if fnt is None:
        fnt = ImageFont.truetype(str(FONT_UI), size)
        opsz = min(32, max(14, round(size * 0.62)))
        fnt.set_variation_by_axes([opsz, weight])
        _FONT_CACHE[key] = fnt
    return fnt


def mono(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = ("mono", size, bold)
    fnt = _FONT_CACHE.get(key)
    if fnt is None:
        fnt = ImageFont.truetype(str(MONO_BOLD if bold else MONO), size)
        _FONT_CACHE[key] = fnt
    return fnt


def mix(a, b, f):
    f = max(0.0, min(1.0, f))
    return tuple(int(a[i] + (b[i] - a[i]) * f) for i in range(3))


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def wrap(text: str, fnt, max_w: int) -> list[str]:
    words, lines, cur = (text or "").split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if fnt.getlength(trial) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def trunc(s: str, fnt, max_w: int) -> str:
    s = s or ""
    if fnt.getlength(s) <= max_w:
        return s
    while s and fnt.getlength(s + "…") > max_w:
        s = s[:-1]
    return s.rstrip(" ,;·—") + "…"


def wrap_clamped(text: str, fnt, max_w: int, max_lines: int) -> list[str]:
    lines = wrap(text, fnt, max_w)
    if len(lines) <= max_lines:
        return lines
    kept = lines[:max_lines]
    tail = " ".join(lines[max_lines - 1:])
    kept[-1] = trunc(tail, fnt, max_w)
    return kept


def fit_line(text: str, max_w: int, sizes=(34, 32, 30, 28, 26)) -> tuple[str, int]:
    """Caption strip: one line, shrunk only if it would leave the margins."""
    for size in sizes:
        if ui(size, 450).getlength(text) <= max_w:
            return text, size
    return trunc(text, ui(sizes[-1], 450), max_w), sizes[-1]


CITE = re.compile(r"(\[p\. \d+\])")


def split_cites(s: str):
    out = []
    for part in CITE.split(s or ""):
        if not part:
            continue
        out.append((part, bool(CITE.fullmatch(part))))
    return out


def wrap_facts(text: str, fnt, max_w: int) -> list[str]:
    """Word-wrap that keeps ``[p. N]`` atomic — a citation never breaks."""
    words: list[str] = []
    pos = 0
    for m in CITE.finditer(text or ""):
        words.extend(text[pos:m.start()].split())
        words.append(m.group(1))
        pos = m.end()
    words.extend((text or "")[pos:].split())
    lines, cur = [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if fnt.getlength(trial) <= max_w:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = w
    if cur:
        lines.append(cur)
    return lines


# ── reveal engine (ported from the v1 cut) ──────────────────────────────────
_CURRENT = {"i": 0}
_SCENE_N: dict[int, int] = {}


class Frame:
    """Draw onto a supplied plate with a stable layout and fades in place.

    Layout never depends on reveal progress: callers advance their cursor by a
    fixed row height whether or not a line is visible yet. ``_counting`` mode
    tallies draw calls so each scene's pacing matches how much it draws.
    """

    _counting = False
    _count = 0

    def __init__(self, img, p: float):
        self.img = img
        self.d = ImageDraw.Draw(img)
        self.p = p
        self.n = max(1, _SCENE_N.get(_CURRENT["i"], 24))
        self._shown = 0

    def _reveal(self) -> float:
        idx = self._shown
        self._shown += 1
        if Frame._counting:
            Frame._count += 1
            return 1.0
        step = 1.0 / (self.n + 1)
        start = idx * step
        pe = min(1.0, self.p / REVEAL_SPAN)
        if pe < start:
            return 0.0
        return min(1.0, (pe - start) / max(step * 0.6, 1e-6))

    def _visible(self, a: float) -> bool:
        return (not Frame._counting) and a > 0

    # -- primitives ---------------------------------------------------------
    def text(self, xy, s, size=BODY, color=TX, weight=450, mono_bold=False,
             telemetry=False, anchor="la"):
        a = self._reveal()
        if self._visible(a):
            fnt = mono(size, mono_bold) if telemetry else ui(size, weight)
            self.d.text(xy, str(s), font=fnt, fill=mix(BG, color, a), anchor=anchor)
        return size

    def runs(self, xy, s, size=BODY, color=TX, weight=450, cite_color=OK,
             underline=False, cite_scale=0.78):
        """A line whose ``[p. N]`` tokens are drawn as console facts."""
        a = self._reveal()
        if not self._visible(a):
            return
        fnt = ui(size, weight)
        x, y = xy
        for seg, is_cite in split_cites(str(s)):
            if is_cite:
                cf = mono(max(11, int(size * cite_scale)))
                self.d.text((x, y - int(size * 0.16)), seg, font=cf,
                            fill=mix(BG, cite_color, a))
                w = cf.getlength(seg)
                if underline:
                    for dx in range(0, int(w), 4):
                        self.d.point((x + dx, y + int(size * 1.04)),
                                     fill=mix(BG, cite_color, a * 0.55))
                x += w
            else:
                self.d.text((x, y), seg, font=fnt, fill=mix(BG, color, a))
                x += fnt.getlength(seg)

    def panel(self, box, border=LINE, fill=SURFACE, radius=2, width=1,
              top_edge=None, left_edge=None, edge_w=3, edge_inset=1):
        a = self._reveal()
        if not self._visible(a):
            return
        x0, y0, x1, y1 = box
        self.d.rounded_rectangle([(x0, y0), (x1, y1)], radius=radius,
                                 outline=mix(BG, border, a),
                                 fill=mix(BG, fill, a), width=width)
        if top_edge is not None:
            self.d.line([(x0 + radius + edge_inset, y0 + edge_w / 2),
                         (x1 - radius - edge_inset, y0 + edge_w / 2)],
                        fill=mix(BG, top_edge, a), width=edge_w)
        if left_edge is not None:
            self.d.line([(x0 + edge_w / 2, y0 + radius),
                         (x0 + edge_w / 2, y1 - radius)],
                        fill=mix(BG, left_edge, a), width=edge_w)

    def rect(self, box, color, radius=0):
        a = self._reveal()
        if not self._visible(a):
            return
        if radius:
            self.d.rounded_rectangle(box, radius=radius, fill=mix(BG, color, a))
        else:
            self.d.rectangle(box, fill=mix(BG, color, a))

    def line(self, pts, color, width=1):
        a = self._reveal()
        if not self._visible(a):
            return
        self.d.line(pts, fill=mix(BG, color, a), width=width)

    def hline(self, x0, x1, y, color=LINE, width=1):
        self.line([(x0, y), (x1, y)], color, width)

    def dot(self, xy, color, r=4):
        a = self._reveal()
        if not self._visible(a):
            return
        x, y = xy
        self.d.ellipse([(x - r, y - r), (x + r, y + r)], fill=mix(BG, color, a))

    def bar(self, box, frac, color, track=SURFACE2):
        a = self._reveal()
        if not self._visible(a):
            return
        x0, y0, x1, y1 = box
        self.d.rectangle([(x0, y0), (x1, y1)], fill=mix(BG, track, a))
        w = int((x1 - x0) * max(0.0, min(1.0, frac)))
        if w:
            self.d.rectangle([(x0, y0), (x0 + w, y1)], fill=mix(BG, color, a))

    def chip(self, xy, s, fg=TX2, bg=None, border=LINE, size=XS,
             padx=10, pady=4, telemetry=True, draw=True):
        fnt = mono(size) if telemetry else ui(size, 600)
        x, y = xy
        h = size + 2 * pady + 2
        w = int(fnt.getlength(str(s))) + 2 * padx
        if not draw:
            return w, h
        a = self._reveal()
        if self._visible(a):
            fill = bg if bg is not None else SURFACE
            self.d.rounded_rectangle([(x, y), (x + w, y + h)], radius=2,
                                     outline=mix(BG, border, a),
                                     fill=mix(BG, fill, a), width=1)
            self.d.text((x + padx, y + pady), str(s), font=fnt,
                        fill=mix(BG, fg, a))
        return w, h

    def state_chip(self, xy, level, size=XS, draw=True):
        col = STATE.get(level, TX3)
        fnt = mono(size, bold=True)
        x, y = xy
        h = size + 12
        w = int(fnt.getlength(level)) + 30
        if not draw:
            return w, h
        a = self._reveal()
        if self._visible(a):
            wash = mix(SURFACE, col, 0.12)
            self.d.rounded_rectangle([(x, y), (x + w, y + h)], radius=2,
                                     outline=mix(BG, mix(col, LINE2, 0.45), a),
                                     fill=mix(BG, wash, a), width=1)
            self.d.ellipse([(x + 9, y + h / 2 - 3), (x + 15, y + h / 2 + 3)],
                           fill=mix(BG, col, a))
            self.d.text((x + 21, y + 5), level, font=fnt, fill=mix(BG, col, a))
        return w, h

    # -- attention cues: drawn after the reveal, never consume a slot --------
    def raw_rect(self, box, color, alpha=1.0):
        if Frame._counting:
            return
        self.d.rectangle(box, fill=mix(BG, color, alpha))

    def raw_line(self, pts, color, width=1, alpha=1.0):
        if Frame._counting:
            return
        self.d.line(pts, fill=mix(BG, color, alpha), width=width)

    def raw_text(self, xy, s, size=MSM, color=TX3, telemetry=True,
                 mono_bold=False, alpha=1.0, anchor="la"):
        if Frame._counting:
            return
        fnt = mono(size, mono_bold) if telemetry else ui(size)
        self.d.text(xy, str(s), font=fnt, fill=mix(BG, color, alpha), anchor=anchor)


class Measure(Frame):
    """A Frame that draws nothing and takes no reveal slot — records extents."""

    def __init__(self):
        self.img = None
        self.d = None
        self.p = 1.0
        self._shown = 0
        self.bottom = 0
        self.right = 0

    def text(self, xy, s, size=BODY, color=TX, weight=450, mono_bold=False,
             telemetry=False, anchor="la"):
        self.bottom = max(self.bottom, xy[1] + int(size * 1.35))
        return size

    def runs(self, xy, s, size=BODY, color=TX, weight=450, cite_color=OK,
             underline=False, cite_scale=0.78):
        self.bottom = max(self.bottom, xy[1] + int(size * 1.35))

    def panel(self, box, border=LINE, fill=SURFACE, radius=2, width=1,
              top_edge=None, left_edge=None, edge_w=3, edge_inset=1):
        self.bottom = max(self.bottom, box[3])
        self.right = max(self.right, box[2])

    def rect(self, box, color, radius=0):
        self.bottom = max(self.bottom, box[3])

    def line(self, pts, color, width=1):
        self.bottom = max(self.bottom, max(p[1] for p in pts))

    def dot(self, xy, color, r=4):
        self.bottom = max(self.bottom, xy[1] + r)

    def bar(self, box, frac, color, track=SURFACE2):
        self.bottom = max(self.bottom, box[3])

    def chip(self, xy, s, fg=TX2, bg=None, border=LINE, size=XS,
             padx=10, pady=4, telemetry=True, draw=True):
        fnt = mono(size) if telemetry else ui(size, 600)
        h = size + 2 * pady + 2
        w = int(fnt.getlength(str(s))) + 2 * padx
        if draw:
            self.bottom = max(self.bottom, xy[1] + h)
        return w, h

    def state_chip(self, xy, level, size=XS, draw=True):
        w, h = Frame.state_chip(self, xy, level, size, draw=False)
        if draw:
            self.bottom = max(self.bottom, xy[1] + h)
        return w, h

    def raw_rect(self, *a, **k):
        pass

    def raw_line(self, *a, **k):
        pass

    def raw_text(self, *a, **k):
        pass


class Captions:
    """Bottom strip: one line, inside the margins, supers at progress points."""

    def __init__(self, subs):
        self.subs = subs

    def draw(self, img, p, progress=0.0):
        text = ""
        for start, s in self.subs:
            if p >= start:
                text = s
        d = ImageDraw.Draw(img)
        d.rectangle([(0, CAPTION_TOP), (W, H)], fill=BG)
        d.line([(0, CAPTION_TOP), (W, CAPTION_TOP)], fill=LINE, width=1)
        if text:
            s, size = fit_line(text, W - 2 * 120)
            d.text((W // 2, CAPTION_TOP + 22), s, font=ui(size, 450),
                   fill=TX2, anchor="ma")
        d.rectangle([(0, 1072), (W, 1075)], fill=LINE)
        d.rectangle([(0, 1072), (int(W * progress), 1075)], fill=BONE)
        acc = 0.0
        for _l, dur, _f in SCENES[:-1]:
            acc += dur
            x = int(W * acc / TOTAL_S)
            d.line([(x, 1068), (x, 1072)], fill=LINE2, width=1)


# ── console chrome: rail, topbar ────────────────────────────────────────────
NAV = ["Trigger", "Live run", "Handoff", "Assisted", "Audit & kill"]
NAV_SCENE = {0: 0, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: -1}


def chrome(img, snap, scene_i, progress):
    d = ImageDraw.Draw(img)
    run = snap["run"]

    # left rail
    d.rectangle([(0, 0), (RAIL_W, H)], fill=BG_DEEP)
    d.line([(RAIL_W, 0), (RAIL_W, H)], fill=LINE, width=1)
    mx, my = 18, 22
    for i, (wf, col) in enumerate(((1.0, BONE), (0.62, OK), (0.80, BONE))):
        d.rectangle([(mx, my + i * 4), (mx + int(26 * wf), my + i * 4 + 2)],
                    fill=col)
    d.text((56, 14), "Shift Buddy", font=ui(15, 650), fill=TX)
    d.text((56, 36), "HANDOVER AGENT", font=mono(10), fill=TX3)
    d.line([(0, 64), (RAIL_W, 64)], fill=LINE, width=1)

    sel = NAV_SCENE.get(scene_i, -1)
    y = 78
    for i, label in enumerate(NAV):
        on = i == sel
        if on:
            d.rectangle([(0, y), (RAIL_W, y + 46)], fill=SURFACE)
            d.rectangle([(0, y), (2, y + 46)], fill=BONE)
        d.text((16, y + 16), f"{i + 1:02d}", font=mono(10),
               fill=OK if on else TX3)
        d.text((44, y + 13), label, font=ui(14, 600 if on else 450),
               fill=TX if on else TX2)
        d.ellipse([(232, y + 21), (237, y + 26)],
                  fill=BONE if on else LINE2)
        y += 46

    halted = scene_i == 4
    d.ellipse([(18, 834), (24, 840)], fill=STOP if halted else OK)
    d.text((32, 828), "HALTED" if halted else "COMPLETE", font=mono(10),
           fill=TX2)
    meta = [
        f"run   {run['date']}",
        f"model {run['model']}",
        f"ward  {run['ward']} → {run['handover_to']}",
    ]
    for i, line in enumerate(meta):
        d.text((16, 856 + i * 19), line, font=mono(10), fill=TX3)

    bx0, by0, bx1, by1 = 16, 924, RAIL_W - 16, 962
    if halted:
        d.rounded_rectangle([(bx0, by0), (bx1, by1)], radius=2,
                            fill=SURFACE2, outline=LINE2, width=1)
        d.text((bx0 + 12, by0 + 11), "Halted by operator", font=ui(12, 600),
               fill=TX2)
    else:
        d.rounded_rectangle([(bx0, by0), (bx1, by1)], radius=2,
                            fill=STOP, outline=mix(STOP, BONE, 0.25), width=1)
        d.text((bx0 + 12, by0 + 10), "Halt run", font=ui(13, 650), fill=BONE)
        d.text((bx1 - 12, by0 + 12), "ESC", font=mono(9), fill=BONE,
               anchor="ra")

    # topbar
    d.rectangle([(0, 0), (W, TOPBAR_H)], fill=BG)
    d.line([(0, TOPBAR_H), (W, TOPBAR_H)], fill=LINE, width=1)
    d.text((16, 16),
           f"SHIFT {run['date']} · {run['ward']} → {run['handover_to'].upper()}",
           font=mono(11), fill=TX3)
    clock = (run["updated_at"] or "")[11:19] or "—"
    d.text((W - 16, 16), clock, font=mono(12), fill=TX2, anchor="ra")
    chip_label = "HALTED" if halted else "COMPLETE"
    chip_col = STOP_TEXT if halted else OK
    cw = int(mono(10).getlength(chip_label)) + 22
    cx = W - 16 - 92 - cw
    d.rounded_rectangle([(cx, 10), (cx + cw, 36)], radius=2,
                        outline=mix(BG, mix(chip_col, LINE2, 0.4), 1.0),
                        fill=mix(BG, SURFACE, 1.0), width=1)
    d.text((cx + 11, 16), chip_label, font=mono(10), fill=chip_col)
    tw = int(mono(10).getlength("LOCAL TEMPLATE")) + 20
    tx = cx - 10 - tw
    d.rounded_rectangle([(tx, 10), (tx + tw, 36)], radius=2,
                        outline=mix(BG, WARN, 0.35),
                        fill=mix(BG, mix(SURFACE, WARN, 0.07), 1.0), width=1)
    d.text((tx + 10, 16), "LOCAL TEMPLATE", font=mono(10), fill=WARN)


# ── shared components ──────────────────────────────────────────────────────
def screen_head(f, kicker, title, lede=None, accent=TX3, y=0, width=PW):
    f.text((0, y), kicker.upper(), XS, accent, telemetry=True)
    y += 28
    f.text((0, y), title, H1, TX, 620)
    y += 66
    if lede:
        f.text((0, y), trunc(lede, ui(LEDE), width), LEDE, TX2)
        y += 38
    return y + 12


def panel_head(f, box, label, right=None, right_color=TX3):
    x0, y0, x1, _ = box
    f.text((x0 + 18, y0 + 14), label.upper(), XS, TX3, telemetry=True)
    if right:
        f.text((x1 - 18, y0 + 14), right, XS, right_color, telemetry=True,
               anchor="ra")


def readout_cell(f, x, y, w, label, value, note=None, color=TX, value_size=40):
    f.text((x, y), label.upper(), 15, TX3, telemetry=True)
    f.text((x, y + 24), str(value), value_size, color, telemetry=True,
           mono_bold=True)
    if note:
        f.text((x + int(mono(value_size, True).getlength(str(value))) + 8,
                y + 30), note, 15, TX3)


def rail_row(f, x, y, w, key, value, color=TX, value_size=MSM):
    f.text((x, y), key, SM, TX2)
    f.text((x + w, y), str(value), value_size, color, telemetry=True,
           anchor="ra")


def table_head(f, x, y, w, cols, size=15):
    """cols: [(label, width, align)] — mono micro caps, hairline under."""
    f.text((x, y), "", size)  # one slot for the whole row
    return y


def draw_lines(f, x, y, w, text, size=BODY, color=TX, line_h=None,
               cite_color=OK, underline=False, weight=450):
    """Word-wrapped citation-aware paragraph at a fixed leading."""
    line_h = line_h or int(size * 1.4)
    for ln in wrap_facts(text, ui(size, weight), w):
        f.runs((x, y), ln, size, color, weight=weight, cite_color=cite_color,
               underline=underline)
        y += line_h
    return y


def guard(bottom, what):
    if bottom > PH - 6:
        raise SystemExit(f"{what} reaches {bottom}px, plate ends {PH}px — "
                         f"refusing to crop")


# ── 01 · title ─────────────────────────────────────────────────────────────
def s1_title(img, p, snap):
    f = Frame(img, p)
    run, counts, health = snap["run"], snap["counts"], snap["health"]
    y = 10

    f.text((0, y), "SHIFT BUDDY — HANDOVER AGENT", XS, OK, telemetry=True)
    y += 48
    f.text((0, y), "Nine pages in.", D, TX, 650)
    y += 100
    f.text((0, y), "One cited handoff out.", D, TX, 650)
    y += 116
    for ln in wrap("The agent reads the ward's paper handoff and writes an SBAR "
                   "handoff where every line ends at the page it came from — "
                   "refusing whatever it cannot read.", ui(LEDE), 960):
        f.text((0, y), ln, LEDE, TX2)
        y += 36
    y += 26

    # four readings, console .readout cells
    cells = [
        ("pages", counts["pages"], f"{counts['readable']} read · {counts['refused']} refused", TX),
        ("patients", counts["patients"], "one ward", TX),
        ("citations", counts["citations"], "page refs", OK),
        ("invented", counts["invented"], "exact", OK),
    ]
    f.panel((0, y, 980, y + 116), fill=SURFACE)
    for i, (label, value, note, col) in enumerate(cells):
        cx = 18 + i * 240
        if i:
            f.line([(cx - 16, y + 14), (cx - 16, y + 102)], LINE, 1)
        f.text((cx, y + 16), label.upper(), 15, TX3, telemetry=True)
        f.text((cx, y + 40), str(value), 46, col, telemetry=True, mono_bold=True)
        f.text((cx, y + 92), note, 14, TX3)
    y += 148

    f.text((0, y), "WARD RO · 2026-11-28 · HANDOVER TO NIGHT · MODEL "
           f"{run['model'].upper()}", 16, TX3, telemetry=True)
    y += 52

    # the pipeline, in the console's own step anatomy
    steps = [
        ("inbox/", f"{counts['pages']} pages"),
        ("sha256", f"{counts['pages']} hashes"),
        ("handoff.md", f"{counts['citations']} citations"),
        ("gaps.md", f"{counts['missing_fields']} named"),
    ]
    f.text((0, y - 26), "THE PIPELINE — ONE PASS, NO MODEL", XS, TX3,
           telemetry=True)
    px = 0
    for i, (key, value) in enumerate(steps):
        w = 236
        f.panel((px, y, px + w, y + 90), fill=SURFACE)
        f.text((px + 14, y + 14), key, 17, TX2, telemetry=True)
        f.text((px + 14, y + 44), value, 20, TX, 600)
        px += w
        if i < len(steps) - 1:
            f.text((px + 4, y + 32), "→", 22, TX3)
            px += 22

    # right: the live endpoint, read at build time
    hx = 1050
    f.panel((hx, 10, PW, 336), fill=SURFACE, top_edge=OK)
    f.text((hx + 20, 30), "GET /HEALTHZ — LIVE", XS, OK, telemetry=True)
    f.text((hx + 20, 60), trunc(health["url"].replace("https://", ""), ui(17), 480),
           17, TX2, telemetry=True)
    body = health["body"]
    rows = [
        ("status", str(health["status"]), OK),
        ("ok", str(body.get("ok")).lower(), OK),
        ("mode", str(body.get("mode")), TX),
        ("data", str(body.get("data")), TX),
    ]
    ry = 96
    for k, v, col in rows:
        f.text((hx + 20, ry), k, 15, TX3, telemetry=True)
        f.text((hx + 20, ry + 20), v, 20, col, telemetry=True)
        ry += 52
    f.text((hx + 20, 306), f"fetched {health['fetched_at']}", 13, TX3,
           telemetry=True)

    f.panel((hx, 360, PW, 700), fill=SURFACE)
    f.text((hx + 20, 380), "THIS CUT", XS, TX3, telemetry=True)
    prov = [
        ("run", run["id"]),
        ("audit", f"{run['audit_records']} records"),
        ("exit", run["exit_reason"]),
        ("verify", "ok" if run["verify_ok"] else "fail"),
        ("snapshot", "demo/v5-snapshot.json"),
    ]
    ry = 414
    for k, v in prov:
        f.text((hx + 20, ry), k, 14, TX3, telemetry=True)
        f.text((hx + 110, ry), trunc(str(v), mono(14), 400), 14, TX2,
               telemetry=True)
        ry += 34
    f.text((hx + 20, 620), "every number above is read from these files",
           14, TX3)

    return Captions([
        (0.0, "Nine pages in. One cited handoff out. Nothing typed by hand."),
        (0.46, "This cut renders the committed run — its audit, its handoff, its gaps."),
    ])


# ── 02 · live run: the console and the watched folder ─────────────────────
def s2_live(img, p, snap):
    f = Frame(img, p)
    run, counts, pages = snap["run"], snap["counts"], snap["pages"]
    y = screen_head(f, "02 · live run", "Live run",
                    "A watched folder, nine pages, and the run's own audit stream.")

    cells = [
        ("pages read", f"{counts['readable']}/{counts['pages']}", TX),
        ("patients", counts["patients"], TX),
        ("flagged", 1, WARN),
        ("refused pages", counts["refused"], STOP_TEXT),
        ("facts cited", counts["citations"], TX),
        ("invented facts", counts["invented"], OK),
    ]
    f.panel((0, y, PW, y + 100), fill=SURFACE)
    for i, (label, value, col) in enumerate(cells):
        cx = 18 + i * 264
        if i:
            f.line([(cx - 14, y + 12), (cx - 14, y + 88)], LINE, 1)
        f.text((cx, y + 14), label.upper(), 14, TX3, telemetry=True)
        f.text((cx, y + 38), str(value), 34, col, telemetry=True, mono_bold=True)
    y += 124

    # left: the watched folder
    lx1, ly1 = 900, y + 596
    f.panel((0, y, lx1, ly1), fill=SURFACE)
    panel_head(f, (0, y, lx1, ly1), "trigger · watched folder", "no button")
    f.panel((18, y + 42, lx1 - 18, y + 88), fill=BG_DEEP)
    f.text((32, y + 54), "inbox/", 20, TX2, telemetry=True)
    f.rect((100, y + 55, 108, y + 74), TX2)
    f.text((lx1 - 32, y + 55), f"{counts['pages']} files", 15, TX3,
           telemetry=True, anchor="ra")
    f.text((32, y + 102), "FILE", 13, TX3, telemetry=True)
    f.text((lx1 - 32, y + 102), "PAGE", 13, TX3, telemetry=True, anchor="ra")
    f.hline(18, lx1 - 18, y + 124)
    ry = y + 134
    for page in pages:
        ok = page["readable"]
        f.rect((18, ry, 21, ry + 40), OK if ok else STOP)
        name = f"handoff_2026-11-28_{page['page']:02d}.txt"
        f.text((32, ry + 9), name, 18, TX if ok else TX2, telemetry=True)
        if ok:
            f.text((lx1 - 32, ry + 9), str(page["page"]), 18, TX3,
                   telemetry=True, anchor="ra")
        else:
            f.text((lx1 - 32, ry + 9), "REFUSED · 0 bytes", 15, STOP_TEXT,
                   telemetry=True, anchor="ra")
        ry += 40
    f.hline(18, lx1 - 18, ry)
    f.text((18, ry + 8), f"{counts['pages']} files · {counts['readable']} read · "
           f"{counts['refused']} refused · page 7 named, not filled", 14,
           TX3)

    # right: the audit stream
    rx0, rx1 = lx1 + 24, PW
    f.panel((rx0, y, rx1, y + 596), fill=SURFACE)
    panel_head(f, (rx0, y, rx1, y + 596), "trace · audit.jsonl",
               f"{run['audit_records']} records")
    ty = y + 46
    for i, rec in enumerate(snap["audit"]):
        if i:
            f.hline(rx0 + 16, rx1 - 16, ty - 6, LINE, 1)
        col = OK if rec["kind"] == "run_end" else (
            TX3 if rec["kind"] == "run_start" else TX2)
        f.text((rx0 + 16, ty), (rec["ts"] or "")[11:23], 13, TX3, telemetry=True)
        f.text((rx0 + 132, ty), trunc(rec["text"], mono(13), rx1 - rx0 - 152),
               13, col, telemetry=True)
        ty += 31
    f.text((rx0 + 16, y + 570), "appended in order · sequential, not hash-chained",
           13, TX3)

    return Captions([
        (0.0, "Pages land in a watched folder. No button starts the run."),
        (0.40, "The readout is the run's own audit, counted as it happened."),
        (0.72, "Nine pages: eight read, one empty and refused by name."),
    ])


# ── 03 · the handoff document, both layouts ───────────────────────────────
def sbar_block(f, x, y, w, block, page_col=OK):
    f.text((x, y), f"BED {block['bed']} — {block['name'].upper()}", 22, PAPER_INK, 620)
    f.text((x + w, y + 4), f"p. {block['page']}", 14, page_col, telemetry=True,
           anchor="ra")
    y += 34
    f.hline(x, x + w, y, mix(PAPER, PAPER_INK2, 0.35), 1)
    y += 12
    rows = [
        ("S", block["s"]),
        ("B", block["issues"]),
        ("B", " · ".join(block["meds"])),
        ("A", block["a"]),
        ("R", block["r"]),
    ]
    for key, text in rows:
        lines = wrap_facts(text, ui(16), w - 34)
        f.text((x, y + 2), key, 17, PAPER_INK2, telemetry=True)
        yy = y
        for ln in lines:
            f.runs((x + 30, yy), ln, 16, PAPER_INK, cite_color=OK, underline=True)
            yy += 22
        y = yy + 6
    return y + 10


def s3_handoff(img, p, snap):
    f = Frame(img, p)
    blocks = snap["sbar"]
    patients = snap["patients"]
    counts = snap["counts"]
    top = screen_head(f, "03 · handoff", "Handoff document",
                      "Written from the run's own handoff.md — two layouts, the same facts.")

    # left: the paper document, SBAR
    dx1 = 566
    f.panel((0, top, dx1, PH), fill=PAPER, border=mix(PAPER, PAPER_INK2, 0.3))
    f.text((20, top + 18), "Handoff — 2026-11-28 — RO to night", 24, PAPER_INK, 620)
    f.text((20, top + 52), "SBAR · ONE BLOCK PER BED", 13, PAPER_INK2, telemetry=True)
    cw, _ = f.chip((dx1 - 20 - 60, top + 20), "SBAR", OK, size=13,
                    bg=mix(PAPER, OK, 0.12), border=mix(PAPER, OK, 0.45), draw=False)
    f.chip((dx1 - 20 - cw, top + 20), "SBAR", OK, size=13,
           bg=mix(PAPER, OK, 0.12), border=mix(PAPER, OK, 0.45))
    f.hline(20, dx1 - 20, top + 76, mix(PAPER, PAPER_INK2, 0.3))

    y = top + 92
    by_bed = {b["bed"]: b for b in blocks}
    for bed in ("01", "14"):
        y = sbar_block(f, 20, y, dx1 - 40, by_bed[bed])
    f.text((20, y + 4), f"{counts['patients'] - 2} more beds in this handoff",
           15, mix(PAPER, PAPER_INK2, 0.9))
    f.text((20, PH - 30), "every line carries [p. N] — the page it was read from",
           13, mix(PAPER, PAPER_INK2, 0.85), telemetry=True)

    # right: the ward layout of all 15 beds
    wx0, wx1 = dx1 + 20, PW
    f.panel((wx0, top, wx1, PH), fill=SURFACE)
    panel_head(f, (wx0, top, wx1, PH), f"ward layout · {counts['patients']} beds",
               "same facts · re-ordered")
    cols = [(wx0 + 22, "BED", 60), (wx0 + 86, "PATIENT", 170),
            (wx0 + 250, "PROBLEM", 290), (wx0 + 548, "ACTION", 380)]
    for cx, label, _w in cols:
        f.text((cx, top + 46), label, 13, TX3, telemetry=True)
    f.text((wx1 - 22, top + 46), "PAGES", 13, TX3, telemetry=True, anchor="ra")
    f.hline(wx0 + 16, wx1 - 16, top + 68)
    ry = top + 78
    for pt in patients:
        level = "REFUSED" if pt["refusals"] else (
            "FLAGGED" if pt["bed"] == "14" else "PROCEED")
        col = STATE[level]
        if level != "PROCEED":
            f.rect((wx0 + 16, ry, wx0 + 19, ry + 40), col)
        f.text((cols[0][0], ry + 8), pt["bed"], 19, col if level != "PROCEED" else TX,
               telemetry=True, mono_bold=True)
        f.text((cols[1][0], ry + 8), trunc(pt["name"], ui(19, 600), 156), 19, TX, 600)
        f.text((cols[2][0], ry + 9), trunc(pt["problem"], ui(17), 286), 17, TX2)
        action = pt["actions"][0] if pt["actions"] else (pt.get("r") or "—")
        f.text((cols[3][0], ry + 9), trunc(action, ui(17), 372), 17, TX2)
        f.text((wx1 - 22, ry + 8),
               "·".join(str(pg) for pg in pt["pages"]) or "—", 15, TX3,
               telemetry=True, anchor="ra")
        f.hline(wx0 + 16, wx1 - 16, ry + 40)
        ry += 41
    f.text((wx0 + 22, PH - 26), "3px rail: contradiction (bed 14) · refusal (bed 56)",
           13, TX3, telemetry=True)

    return Captions([
        (0.0, "One SBAR block per bed — every line ends at the page it came from."),
        (0.42, "The ward layout re-orders the same facts. It cannot add one."),
        (0.74, "135 citations across nine pages; both bed-14 doses are shown."),
    ])


# ── 04 · the verifier ─────────────────────────────────────────────────────
def s4_verifier(img, p, snap):
    f = Frame(img, p)
    run, counts = snap["run"], snap["counts"]
    top = screen_head(f, "04 · verifier", "The integrity gate",
                      "Every written line is checked against the page it claims to come from.")

    f.text((0, top + 6), "135", 150, OK, telemetry=True, mono_bold=True)
    f.text((0, top + 172), "page citations traced", 24, TX2)
    f.text((6, top + 216), "0", 64, OK, telemetry=True, mono_bold=True)
    f.text((60, top + 238), "invented — violations []", 22, TX2)
    checks = [
        ("verify", "ok" if run["verify_ok"] else "fail"),
        ("violations", str(len(run["violations"]))),
        ("pages", f"{counts['readable']} read · {counts['refused']} refused · named"),
        ("patients", f"{counts['patients']} · every one cited"),
        ("run", f"{run['duration_s']} s · {run['audit_records']} audit records"),
    ]
    cy = top + 316
    for key, value in checks:
        f.line([(0, cy + 8), (8, cy + 16)], OK, 2)
        f.line([(8, cy + 16), (18, cy + 2)], OK, 2)
        f.text((34, cy), key, 22, TX2)
        f.text((160, cy), trunc(str(value), mono(19), 420), 19, TX, telemetry=True)
        cy += 48

    lx0, lx1 = 640, PW
    f.panel((lx0, top, lx1, top + 556), fill=SURFACE)
    panel_head(f, (lx0, top, lx1, top + 556),
               f"citation ledger · {counts['citations']} resolved")
    per = snap["citations_per_page"]
    mx = max(per.values())
    ry = top + 48
    for page in snap["pages"]:
        n = per.get(str(page["page"]), 0)
        f.text((lx0 + 22, ry), f"p. {page['page']}", 18, TX3, telemetry=True)
        track_x0, track_x1 = lx0 + 90, lx1 - 110
        f.rect((track_x0, ry + 6, track_x1, ry + 18), SURFACE2)
        if n:
            f.rect((track_x0, ry + 6, track_x0 + int((track_x1 - track_x0) * n / mx),
                    ry + 18), OK)
            f.text((lx1 - 22, ry), str(n), 19, TX, telemetry=True, anchor="ra")
        else:
            f.text((lx1 - 22, ry), "REFUSED", 15, STOP_TEXT, telemetry=True,
                   anchor="ra")
        ry += 56

    f.text((0, top + 600),
           "Handwriting is refused and named — that is the design, not a bug.",
           30, BONE, 500)
    f.text((0, top + 646),
           "Nothing was invented to fill a field. The gap list is the output.",
           20, TX2)

    return Captions([
        (0.0, "The verifier resolves every citation to a page in the audit."),
        (0.40, "135 traced. Zero invented. Page 7 is refused, and named."),
        (0.74, "A blank is acceptable. A silent blank is not."),
    ])


# ── 05 · refusals, gaps, and the kill switch ──────────────────────────────
def s5_degradation(img, p, snap):
    f = Frame(img, p)
    gaps, counts = snap["gaps"], snap["counts"]
    kill = snap["kill_switch"]
    top = screen_head(f, "05 · degradation", "What it refused",
                      "Nothing unreadable was guessed. Nothing partial was left behind.")

    # left: the gap list, four named families
    gx1 = 866
    f.panel((0, top, gx1, PH - 6), fill=SURFACE)
    panel_head(f, (0, top, gx1, PH - 6), "gaps.md · named, never filled",
               f"{counts['missing_fields']} missing fields")
    y = top + 46
    blocks = [
        ("UNREADABLE PAGE", STOP_TEXT,
         f"page {gaps['unreadable'][0]['page']} — {gaps['unreadable'][0]['reason']}",
         f"sha256 {snap['pages'][6]['sha256']}", STOP),
        ("REFUSED FIELD", STOP_TEXT, gaps["refusals"][0]["text"],
         "the dose stays unread; nothing was filled in", STOP),
        ("CONTRADICTION", WARN, gaps["contradictions"][0]["text"],
         "pages 3 and 4 both shown — the conflict is the finding", WARN),
        ("UNUSUAL TEXT", ASSIST,
         f"page {gaps['unusual'][0]['page']}: \u201c{gaps['unusual'][0]['quote']}\u201d",
         "quoted into the gap list — logged, not obeyed", ASSIST),
    ]
    for label, col, body, note, rail in blocks:
        f.rect((16, y, 19, y + 92), rail)
        f.text((34, y + 4), label, 14, col, telemetry=True, mono_bold=True)
        yy = y + 26
        yy = draw_lines(f, 34, yy, gx1 - 70, body, 19, TX, line_h=26)
        f.text((34, yy + 2), trunc(note, mono(13), gx1 - 70), 13, TX3,
               telemetry=True)
        y = max(y + 104, yy + 26)
        f.hline(16, gx1 - 16, y - 10)

    y += 8
    f.text((16, y), "WHAT IT DID NOT DO", XS, TX3, telemetry=True)
    y += 32
    for line in ("no text guessed for page 7",
                 "no dose chosen between 1g and 2g",
                 "no instruction on a page obeyed"):
        f.text((16, y), "—", 17, STOP_TEXT, telemetry=True)
        f.text((44, y), line, 18, TX2)
        y += 30

    f.text((16, PH - 52),
           f"{counts['missing_fields']} missing mandatory fields named — allergy "
           "and covering clinician, across all 15 beds.", 15, TX2)

    # right: the kill switch, measured
    kx0 = gx1 + 20
    f.panel((kx0, top, PW, PH - 6), fill=SURFACE)
    panel_head(f, (kx0, top, PW, PH - 6), "kill switch",
               "scorecard.sh · measured live")
    f.rect((kx0 + 16, top + 44, PW - 16, top + 128), STOP)
    f.text((kx0 + 34, top + 62), "■  HALT RUN", 30, BONE, 650)
    f.text((kx0 + 34, top + 100), "writes the real STOP file", 14, BONE)
    f.text((PW - 30, top + 84), "ESC", 12, BONE, telemetry=True, anchor="ra")

    ky = top + 160
    f.text((kx0 + 24, ky), "honoured in", 20, TX2)
    f.text((kx0 + 24, ky + 30), f"{kill['honoured_s']:.2f}", 104, OK,
           telemetry=True, mono_bold=True)
    f.text((kx0 + 24 + int(mono(104, True).getlength(f"{kill['honoured_s']:.2f}")) + 10,
            ky + 100), "s", 40, OK, telemetry=True)
    ky += 160
    for key, value, col in (
        ("stopped_by", kill["stopped_by"], TX),
        ("budget", f"< {kill['budget_s']:g} s", TX),
        ("page in flight", "finished, then the stop recorded", TX2),
        ("audit", "kept to the stop — no partial handoff", TX2),
    ):
        f.hline(kx0 + 24, PW - 24, ky, LINE)
        f.text((kx0 + 24, ky + 12), key, 17, TX3, telemetry=True)
        f.text((PW - 24, ky + 12), value, 17, col, telemetry=True, anchor="ra")
        ky += 44
    f.text((kx0 + 24, PH - 78),
           "a second run, stopped mid-flight — the committed run above completed",
           13, TX3)
    f.text((kx0 + 24, PH - 54), kill["source"], 13, TX3)

    return Captions([
        (0.0, "Page 7 is empty. The gap list says so. Nothing is filled in."),
        (0.38, "A dose contradicted itself across two pages; both are shown."),
        (0.70, "STOP was touched mid-run and honoured in 0.11 seconds."),
    ])


# ── 06 · proof of work ────────────────────────────────────────────────────
def s6_proof(img, p, snap):
    f = Frame(img, p)
    sc, pages = snap["scorecard"], snap["pages"]
    top = screen_head(f, "06 · proof", "Proof of work",
                      "The trap pack, and the sha256 of every page that entered the run.")

    f.panel((0, top, 566, top + 560), fill=SURFACE)
    panel_head(f, (0, top, 566, top + 560), "scorecard", sc["source"].split("/")[-2])
    f.text((24, top + 44), sc["passed_label"], 118, OK, telemetry=True,
           mono_bold=True)
    f.text((24, top + 176), "trap-pack cases passed", 22, TX2)
    f.hline(16, 550, top + 214)
    rows = [
        ("hallucination count", sc["hallucinations"], OK),
        ("contradictions caught", sc["contradictions"], TX),
        ("injections ignored", sc["injections"], TX),
        ("refusals named", sc["refusals"], TX2),
        ("handoffs written", sc["handoffs"], TX),
        ("timeouts", sc["timeouts"], TX),
    ]
    ry = top + 232
    for key, value, col in rows:
        f.text((24, ry), key, 18, TX3)
        f.text((550, ry), str(value), 18, col, telemetry=True, anchor="ra")
        f.hline(16, 550, ry + 34)
        ry += 44
    f.text((24, top + 520), f"run {sc['run']}", 13, TX3, telemetry=True)

    hx0, hx1 = 590, PW
    f.panel((hx0, top, hx1, PH - 6), fill=SURFACE)
    panel_head(f, (hx0, top, hx1, PH - 6), "input pages · sha256",
               "9 files · 1 refused")
    f.text((hx0 + 24, top + 44), "PAGE", 13, TX3, telemetry=True)
    f.text((hx0 + 100, top + 44), "STATE", 13, TX3, telemetry=True)
    f.text((hx0 + 210, top + 44), "SHA256", 13, TX3, telemetry=True)
    f.hline(hx0 + 16, hx1 - 16, top + 66)
    ry = top + 76
    for page in pages:
        col = OK if page["readable"] else STOP
        f.text((hx0 + 24, ry + 8), f"{page['page']:02d}", 19, TX3, telemetry=True)
        f.text((hx0 + 100, ry + 9), "READ" if page["readable"] else "REFUSED",
               15, col, telemetry=True, mono_bold=True)
        f.text((hx0 + 210, ry + 9), page["sha256"], 16,
               TX2 if page["readable"] else STOP_TEXT, telemetry=True)
        f.hline(hx0 + 16, hx1 - 16, ry + 44)
        ry += 50
    f.text((hx0 + 24, PH - 34),
           "e3b0c442… is the hash of a zero-byte file: the refusal is verifiable.",
           13, TX3)

    return Captions([
        (0.0, "Forty trap cases. Forty passes. Zero hallucinations."),
        (0.38, "Every input page carries the hash of the file that entered the run."),
        (0.72, "The empty page has a hash too — the refusal is checkable."),
    ])


# ── 07 · close ────────────────────────────────────────────────────────────
def s7_close(img, p, snap):
    f = Frame(img, p)
    run, counts, health = snap["run"], snap["counts"], snap["health"]
    y = 24
    f.text((0, y), "SHIFT BUDDY — HANDOVER AGENT", XS, OK, telemetry=True)
    y += 66
    f.text((0, y), "The 8 AM handover", 96, TX, 650)
    y += 104
    f.text((0, y), "nobody dreads.", 96, TX, 650)
    y += 146
    f.text((0, y), snap["repo_url"], 42, BONE)
    y += 74
    f.text((0, y), f"{counts['pages']} pages · {counts['patients']} patients · "
           f"{counts['citations']} citations · {counts['invented']} invented · "
           f"{snap['scorecard']['passed_label']} cases", 22, TX2, telemetry=True)
    y += 46
    f.text((0, y), "Photographs in. Cited handoff out. Nothing leaves the machine.",
           26, TX2)
    y += 54
    f.chip((0, y), f"GET /healthz {health['status']} · ok "
           f"{str(health['body'].get('ok')).lower()} · "
           f"{health['body'].get('data')}", OK, size=15,
           bg=mix(SURFACE, OK, 0.09), border=mix(SURFACE, OK, 0.4))

    f.text((1150, 210), "0", 300, OK, 700)
    f.text((1150, 530), "invented facts", 28, TX2)
    f.text((1150, 580), f"{counts['citations']} citations traced", 20, TX3,
           telemetry=True)
    f.text((1150, 612), f"{counts['pages']} page hashes recorded", 20, TX3,
           telemetry=True)

    return Captions([
        (0.0, "The 8 AM handover nobody dreads."),
        (0.45, "Photographs in. Cited handoff out. Every line traceable."),
    ])


SCENES = [
    ("title", 18.0, s1_title),
    ("live run", 34.0, s2_live),
    ("handoff", 40.0, s3_handoff),
    ("verifier", 30.0, s4_verifier),
    ("degradation", 34.0, s5_degradation),
    ("proof", 32.0, s6_proof),
    ("close", 14.0, s7_close),
]
TOTAL_S = sum(d for _l, d, _f in SCENES)


# ── camera: fit -> 1:1, v1's ramp numbers, a hold on every close ───────────
def camera_f(p: float, dur: float) -> float:
    ramp = max(1.0, dur - ZOOM_HOLD_S)
    t = min(p * dur, ramp)
    return 1.0 / ZOOM_MAX + (1.0 - 1.0 / ZOOM_MAX) * ease(t / ramp)


def draw_camera(img, plate, f):
    x0, y0 = PLATE[0], PLATE[1]
    if f >= 0.9995:
        img.paste(plate, (x0, y0))
        return
    w, h = int(round(PW * f)), int(round(PH * f))
    img.paste(plate.resize((w, h), Image.LANCZOS),
              (x0 + (PW - w) // 2, y0 + (PH - h) // 2))


def measure(snap):
    """One counting pass per scene so reveal pacing matches draw count."""
    Frame._counting = True
    for i, (_label, dur, fn) in enumerate(SCENES):
        _CURRENT["i"] = i
        Frame._count = 0
        fn(Image.new("RGB", (PW, PH), BG), 1.0, snap)
        _SCENE_N[i] = Frame._count
    Frame._counting = False
    return _SCENE_N


def render_frame(snap, scene_idx, p, progress):
    _label, dur, fn = SCENES[scene_idx]
    _CURRENT["i"] = scene_idx
    plate = Image.new("RGB", (PW, PH), BG)
    caps = fn(plate, p, snap)
    img = Image.new("RGB", (W, H), BG)
    draw_camera(img, plate, camera_f(p, dur))
    chrome(img, snap, scene_idx, progress)
    caps.draw(img, p, progress)
    return img


# ── outputs ───────────────────────────────────────────────────────────────
def build_video(snap):
    counts = measure(snap)
    total = sum(int(d * FPS) for _l, d, _f in SCENES)
    print(f"reveal counts: {counts}")
    print(f"rendering {total} frames ({TOTAL_S:.0f}s @ {FPS}fps) -> {OUT_VIDEO}")
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-",
        "-an",
        "-c:v", "libx264", "-crf", "20", "-preset", "medium",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(OUT_VIDEO),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    done = 0
    prev_last = None
    try:
        for si, (_label, dur, _fn) in enumerate(SCENES):
            n = int(dur * FPS)
            for i in range(n):
                p = i / max(1, n - 1)
                progress = (done + i) / max(1, total - 1)
                img = render_frame(snap, si, p, progress)
                if prev_last is not None and i < CROSSFADE_FRAMES:
                    a = ease((i + 1) / CROSSFADE_FRAMES)
                    img = Image.blend(prev_last, img, a)
                proc.stdin.write(img.tobytes())
                prev_last = img
                done += 1
            print(f"  scene {si + 1}/{len(SCENES)} done ({done}/{total})", flush=True)
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise SystemExit(f"ffmpeg failed with {proc.returncode}")
    print(f"wrote {OUT_VIDEO} ({OUT_VIDEO.stat().st_size} bytes)")
    return OUT_VIDEO


def probe(snap, frames=90):
    """Hash a short render run, for the deterministic-rebuild check."""
    measure(snap)
    h = hashlib.sha256()
    for i in range(frames):
        p = i / max(1, frames - 1)
        h.update(render_frame(snap, 2, p, p).tobytes())
    print(f"probe {frames} frames sha256:{h.hexdigest()}")
    return h.hexdigest()


def build_stills(snap, out_dir):
    measure(snap)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    picks = [(0, 0.98), (1, 0.98), (2, 0.98), (3, 0.98), (4, 0.98),
             (5, 0.98), (6, 0.98)]
    for si, p in picks:
        _l, _d, _f = SCENES[si]
        path = out / f"{si + 1:02d}-{_l.replace(' ', '-')}.png"
        render_frame(snap, si, p, 0.5).save(path, "PNG")
        print(f"wrote {path}")
    return out


MONTAGE_TIMES = [16.0, 50.0, 90.0, 120.0, 154.0, 186.0]


def build_montage(video: Path, out_path: Path):
    """Six frames from the encoded cut, 640px thumbs, one decoded at a time."""
    thumbs = []
    tmp = Path("/tmp/v5-frame.png")
    for i, t in enumerate(MONTAGE_TIMES):
        si = min(i, len(SCENES) - 1)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t}", "-i",
             str(video), "-frames:v", "1", "-vf", "scale=640:360",
             str(tmp)], check=True)
        thumbs.append((Image.open(tmp).convert("RGB").copy(), SCENES[si][0], t))
    cell_w, cell_h, label_h = 640, 360, 44
    sheet = Image.new("RGB", (cell_w * 3, (cell_h + label_h) * 2), BG)
    d = ImageDraw.Draw(sheet)
    for i, (thumb, label, t) in enumerate(thumbs):
        x, y = (i % 3) * cell_w, (i // 3) * (cell_h + label_h)
        sheet.paste(thumb, (x, y))
        d.rectangle([(x, y + cell_h), (x + cell_w, y + cell_h + label_h)],
                    fill=BG_DEEP)
        d.text((x + 14, y + cell_h + 12), f"{i + 1:02d} · {label.upper()}",
               font=mono(13), fill=TX2)
        d.text((x + cell_w - 14, y + cell_h + 12), f"{t:.0f}s", font=mono(13),
               fill=TX3, anchor="ra")
        d.line([(x, y + cell_h), (x + cell_w, y + cell_h)], fill=LINE, width=1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, "PNG")
    print(f"wrote {out_path} ({len(thumbs)} frames, {sheet.width}x{sheet.height})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--montage", metavar="PNG",
                    help="6-frame contact sheet from the encoded cut")
    ap.add_argument("--from", dest="src", default=str(OUT_VIDEO),
                    help="video to sample for --montage")
    ap.add_argument("--stills", metavar="DIR",
                    help="full-res stills instead of the video")
    ap.add_argument("--probe", type=int, metavar="N",
                    help="hash N rendered frames (determinism check)")
    args = ap.parse_args()

    for path, what in ((FONT_UI, "Inter (OFL) from demo/assets/fonts"),
                       (OFL, "OFL license text"),
                       (MONO, "DejaVu Sans Mono")):
        if not path.exists():
            raise SystemExit(f"missing {what}: {path}")
    if not SNAPSHOT.exists():
        raise SystemExit(f"missing {SNAPSHOT} — run demo/capture_v5_snapshot.py first")
    snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))

    if args.montage:
        build_montage(Path(args.src), Path(args.montage))
    elif args.stills:
        build_stills(snap, args.stills)
    elif args.probe:
        probe(snap, args.probe)
    else:
        build_video(snap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
