"""The counterweight: no number or identifier in prose outside the facts.

This module re-reads the composed text and asserts every numeric/identifier
token appears in the structured summary, in a page reference, or in the run
date.  A token it cannot place is a violation and the handoff must not ship.
"""

from __future__ import annotations

import re

_PAGE_REF = re.compile(r"\[p\.\s*[\d,\s]+\]|\bpages?\s+\d+\b", re.I)
_ISO = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:[+-]\d{2}:?\d{2}|Z)?)?"
)
_MRN = re.compile(r"\b\d{2,4}-\d{2,6}\b")
_CLOCK = re.compile(r"\b\d{1,2}:\d{2}\b")
_HOURLY = re.compile(r"\b(\d+)\s*-\s*hourly\b", re.I)
_INTERVAL = re.compile(r"\bPT(\d+)H\b", re.I)
_HOURS = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\b", re.I)
_MINUTES = re.compile(r"\b(\d+)\s*(?:min|mins|minute|minutes)\b", re.I)
_DOSE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|µg|kg|g|ml|l|units?|iu|%)", re.I)
_FRACTION = re.compile(r"\b\d+/\d+\b")
_DAY = re.compile(r"\bday\s+(\d+)(?:\s+of\s+(\d+))?\b", re.I)
_BED = re.compile(r"\b(?:bed|bay)\s*(\d+)\b", re.I)
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")
_QUOTED = re.compile(r"['\"“”]([^'\"“”]{2,60})['\"“”]")

_TOKEN_KINDS = (
    ("date/time", _ISO),
    ("MRN", _MRN),
    ("clock time", _CLOCK),
    ("interval", _HOURLY),
    ("interval", _INTERVAL),
    ("duration", _HOURS),
    ("duration", _MINUTES),
    ("dose", _DOSE),
    ("fraction", _FRACTION),
    ("day count", _DAY),
    ("bed", _BED),
    ("number", _NUMBER),
    ("quoted name", _QUOTED),
)


def _normalise(value: str) -> str:
    return str(value).strip().lower()


def _tokens_with_kind(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    remaining = _PAGE_REF.sub(" ", str(text or ""))

    def take(pattern, kind, normalise=None, group=0):
        nonlocal remaining
        for match in pattern.finditer(remaining):
            value = match.group(group)
            if value is None:
                continue
            value = normalise(value) if normalise else value
            token = _normalise(value)
            if token:
                found.append((token, kind))
        remaining = pattern.sub(" ", remaining)

    take(_ISO, "date/time")
    take(_MRN, "MRN")
    take(_CLOCK, "clock time")
    take(_HOURLY, "interval", lambda v: re.sub(r"\s*", "", v))
    take(_INTERVAL, "interval")
    take(_HOURS, "duration", lambda v: re.sub(r"\s*", "", v))
    take(_MINUTES, "duration", lambda v: re.sub(r"\s*", "", v))
    take(_DOSE, "dose", lambda v: re.sub(r"\s*", "", v))
    take(_FRACTION, "fraction")
    for group in (1, 2):
        take(_DAY, "day count", group=group)
    take(_BED, "bed", group=1)
    take(_NUMBER, "number")
    take(_QUOTED, "quoted name", group=1)
    return found


_CITED_PAGE = re.compile(r"\[p\.\s*([\d,\s]+)\]|\bpages?\s+(\d+)\b", re.I)


def _cited_pages(text: str) -> set[int]:
    pages: set[int] = set()
    for match in _CITED_PAGE.finditer(text or ""):
        group = match.group(1) or match.group(2) or ""
        for number in re.findall(r"\d+", group):
            pages.add(int(number))
    return pages


def _page_numbers(value) -> set[int]:
    if not isinstance(value, dict):
        return set()
    raw = value.get("pages")
    if raw is None:
        raw = value.get("page")
    candidates = raw if isinstance(raw, (list, tuple, set)) else [raw]
    pages: set[int] = set()
    for candidate in candidates:
        try:
            pages.add(int(candidate))
        except (TypeError, ValueError):
            pass
    return pages


def _allowed(summary: dict) -> tuple[dict[int, set[str]], set[str]]:
    by_page: dict[int, set[str]] = {}
    general: set[str] = set()

    def visit(value, pages: set[int] | None) -> None:
        if isinstance(value, dict):
            own = _page_numbers(value)
            for child in value.values():
                visit(child, own or pages)
        elif isinstance(value, (list, tuple, set)):
            for child in value:
                visit(child, pages)
        elif value is not None:
            tokens = {_normalise(str(value))}
            tokens.update(token for token, _ in _tokens_with_kind(str(value)))
            tokens.discard("")
            if pages:
                for page in pages:
                    by_page.setdefault(page, set()).update(tokens)
            else:
                general.update(tokens)

    visit(summary or {}, None)
    return by_page, general


def verify(handoff_text: str, summary: dict) -> tuple[bool, list[str]]:
    """Return (ok, violations).  ok is True only when every token is a fact."""
    by_page, general = _allowed(summary)
    all_pages = general.copy()
    for tokens in by_page.values():
        all_pages.update(tokens)
    violations: list[str] = []
    seen: set[str] = set()
    for line in (handoff_text or "").splitlines():
        cited = _cited_pages(line)
        allowed = all_pages
        if cited:
            allowed = general.copy()
            for page in cited:
                allowed.update(by_page.get(page, ()))
        for token, kind in _tokens_with_kind(line):
            if token in allowed or token in seen:
                continue
            seen.add(token)
            violations.append(f"{kind} '{token}' is not present in the facts")
    return (not violations), violations
