# AGENT.md — the agent, in the format judges read

Track: Open · Pitch: turns photographed night-shift paper notes into a structured SBAR
SBAR handoff and a gap list — unattended, local-only, with a kill switch.

## Architecture
Deterministic core, templated narrative. Full pipeline in `ARCHITECTURE.md`:
`inbox/ → ingest (hash, order, refuse unreadable) → extract (OCR + deterministic matching,
no LLM) → structure (bed/ID, drug-day arithmetic, action due-times) → rules (contradictions,
duplicates, missing fields) → compose (deterministic template writes SBAR from facts only;
local-GGUF narrative lane specified in STACK-FREEZE.md, not wired in v1) → verify (every
number in prose must exist in the facts, else the run fails) → out/<date>/ + audit.jsonl`.

## Tools
Tools: local files; OCR lane (optional, RapidOCR, pip-installable); composer is a
deterministic template in the submitted path (model: template in status.json); local-GGUF
narrative lane specified in STACK-FREEZE.md, not wired in v1.

## Permissions
Enforced table in `PERMISSIONS.md`. Read inbox + model dir; write out/ + audit; nothing else;
zero network egress.

The unattended agent pipeline has zero network egress; the console has a separate opt-in assisted-read lane (human-pressed, BYOK key from the browser, identity lines redacted before sending) that is not part of the agent run.

## Limits (what it will not do)
No diagnosis, no dose advice, no sending, no hospital integration, no multi-user, no cloud
sync. It drafts a handoff for a human to read and stops.

## Trace
Every run leaves `audit.jsonl` (input hashes, model, per-field confidence, refusals,
kill-switch events) plus `summary.json`. Judge-replayable with the committed fixtures.
