# VLM feasibility probe — qwen3-vl:2b-instruct (LOCAL, aggregate only)

No patient text, name, MRN or bed number appears here. Raw transcriptions
stay local under rehearsal/out/vlm/ (restricted).

- Pages tested: 0/6
- Mean seconds/page: 0.0
- Mean VLM chars/page: 0
- Mean OCR chars/page (same pages): 0
- VLM strict-MR detection: 0/0
- VLM loose-MR detection: 0/0
- VLM quoted-name detection: 0/0

## Per-page (aggregate)
| page | s | vlm chars | ocr chars | MR | name |
|---|---|---|---|---|---|

## Verdict — measured 23 Nov 2026 (probe runs + tuned single-page test)

The batch probe did not complete: all 6 pages exceeded the script's 600 s timeout
(ollama default 2 threads → one clean page measured 625.9 s). With tuned `num_thread: 8`
one page took **308.1 s** and produced **89 chars / 32 tokens** — only the printed
letterhead, never the handwriting body (done_reason: length). The lane therefore fails
both gates: **~20× too slow** for the < 5 min / 20 patients budget, and **near-nil
comprehension** of handwritten content at 2B scale on phone photos. Raw transcriptions
stay under rehearsal/out/vlm/ (restricted). Aggregate conclusion only; no patient text
reproduced here.

**Final call: v1 refuses-and-flags handwriting. Confirmed by evidence.** Record and
rationale now in the entry repo: shift-buddy-handover/STACK-FREEZE.md (23 Nov section).
Post-event candidates: GOT-OCR2.0 / PaddleOCR-VL / preprocessing crops / GPU.
