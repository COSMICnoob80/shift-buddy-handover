# Progress-note isolation — the clean handwriting number (20 Nov 2026)

Run 3. Pool: 40 real pages from ~/phone-harvest/safe_test. Classifier split the mixed
corpus into subsets; this report measures the subset that matters: the **17 true progress
notes** (plus context subsets for comparison). OCR config is the frozen STACK-FREEZE.md
config (RapidOCR PP-OCRv4, det_limit_side_len=1600, det_limit_type=max, use_cls=false).
No patient text, name, MRN or bed number appears in this report.

## Headline
| Subset | Pages | Empty | Chars (median) | Conf (mean) | MR detected | MR labeled | Name | Refused |
|---|---|---|---|---|---|---|---|---|
| **S1 progress notes** | **17** | 0 | **372** | **0.76** | **4** | **0** | **0** | **13 (76%)** |
| Handwritten ward (all) | 23 | 0 | 477 | 0.79 | 9 | 3 | 3 | 14 (61%) |
| Rx | 3 | 0 | 834 | 0.89 | 3 | 3 | 3 | 0 |
| Printed | 9 | 0 | 2130 | 0.95 | 2 | 1 | 2 | 6 |
| Mixed corpus | 40 | 0 | 699 | 0.85 | 12 | 4 | 5 | 27 (68%) |

## What the numbers say
1. **The mixed-pile 68% refusal was not an artifact.** On the 17 genuine progress notes the
   refusal rate is **76%** — progress notes are the *hardest* subset, not the easiest. They
   have the lowest mean confidence (0.76 vs 0.95 printed) and the fewest identity signals.
2. **Identity recovery is the real failure.** MR-like detection fires on 4/17 pages but the
   labelled-MR rule accepts **0/17**; quoted-name detection is **0/17**; dates 8/17. On a
   handoff, that means 13 of 17 pages cannot be attached to a patient by the pipeline —
   exactly the case where guessing would be dangerous.
3. **It is not silence.** OCR returns a median 372 characters per progress note (min 90,
   max 1010) at 0.76 confidence. It reads *fragments* — enough to look plausible in a demo,
   not enough to trust. This is the worst kind of failure: fluent-looking partial text.
4. **Stability warning:** 4 pages (P27, P32, P34, P39) have config-agreement < 0.60 (min
   0.14) — the two configs disagree massively there. Those pages should be treated as
   unreadable regardless of what text comes out.

## Decision this supports
v1's refusal-and-flag stance is correct for these pages, but refusal alone on 76% of
progress notes makes the handoff thin. This is the quantified case for the vision triage
lane: send only OCR-refused pages to a local vision model and keep printed pages on fast
OCR. The go/no-go evidence is the VLM feasibility probe (vlm-feasibility.md).

## Method notes / fixes
- `re_measure.py` previously loaded empty per-page caches (page_id missing, hashed page
  files) and printed `pages: 0` for every subset. Fixed 20 Nov: metrics now load from
  `out/real/subset.json`, which carries page_id and all metric fields.
- Rehearsal venv was broken (uv python 3.14 interpreter deleted from disk); rebuilt on
  system python 3.12 with rapidocr_onnxruntime.
- Raw per-page data lives in rehearsal/out/real/ (restricted, local only).
