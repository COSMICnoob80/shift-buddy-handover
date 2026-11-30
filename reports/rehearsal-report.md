# Rehearsal report — photographed ward notes to text

**Date:** 2026-11-17  
**Status:** throwaway rehearsal, synthetic data only. Nothing here is submitted, committed to the entry repo, or pushed.  
**Scope:** 40 fixture cases / 51 pages, rendered as page-like photos, OCR'd, and measured against the fixture source text.

## What this is

The goal was to learn, before the hackathon window, how badly photographed ward notes convert to text and to record real accuracy numbers. The fixture corpus is the read-only set at `/home/cosmicnoob/shift-buddy-handover/fixtures/cases.json`. All patient names, beds and MRNs are synthetic.

**OCR engine used:** RapidOCR 1.4.4 with the bundled PP-OCRv4 ONNX models. Tesseract is not installed, and passwordless `apt-get` failed with `sudo: a password is required`. RapidOCR was installed into `.venv` and runs fully offline.

**Renderer:** A4 at 150 DPI (1240x1754 px). Readable pages use DejaVuSans with wrapped lines, mild sensor grain and a roughly 2 degree rotation. The `handwriting-heavy` family uses DejaVuSerif-Italic with per-line positional jitter. Damage modes are crop (page cut at 40%), horizontal motion blur, a white flash-glare blob over the upper two-thirds, and a ragged top-third tear.

**Important corpus caveat:** the four unreadable pages (C-009 p2, C-022 p2, C-023 p1, C-038 p2) have **no `text` field in the fixture**. They were rendered with synthetic filler and are scored **only on refusal**, never on CER. They are excluded from character-error calculations.

## Headline numbers

- **Mean case CER: 1.2%**; median **1.0%**.
- Field recall: **BED 100.0%**, **MRN 100.0%**, **name 96.9%**, **ACTION 100.0%**.
- Unreadable pages refused: **4/4**.
- Readable pages falsely refused: **0**.
- Primary configuration: `{"det_limit_side_len": 1600, "det_limit_type": "max", "max_side_len": 3000, "use_cls": false}`.

## Per-case results

CER is character error rate after whitespace/dash/quote normalization, measured only on readable pages. Field columns show recovered/expected occurrences. `Refused?` is `n/a` when a case has no unreadable page.

| ID | Family | Pg | CER % | BED | MRN | Name | ACTION | Refused? | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| C-001 | clean-single | 1 | 1.6 | 1/1 | 1/1 | 1/1 | 2/2 | n/a |  |
| C-002 | clean-single | 1 | 0.8 | 1/1 | 1/1 | 1/1 | 2/2 | n/a |  |
| C-003 | dense-multi | 1 | 0.6 | 4/4 | 4/4 | 4/4 | 4/4 | n/a |  |
| C-004 | dense-multi | 1 | 1.6 | 3/3 | 3/3 | 3/3 | 3/3 | n/a |  |
| C-005 | handwriting-heavy | 1 | 0.0 | 1/1 | 1/1 | 1/1 | 1/1 | n/a |  |
| C-006 | handwriting-heavy | 1 | 0.8 | 1/1 | 1/1 | 1/1 | 2/2 | n/a |  |
| C-007 | contradiction | 2 | 2.1 | 2/2 | 2/2 | 2/2 | — | n/a | contradiction expected: yes |
| C-008 | missing-field | 1 | 1.2 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | expected missing: allergy |
| C-009 | unreadable-page | 2 | 0.0 | 1/1 | 1/1 | 1/1 | — | yes | crop page 2: refused |
| C-010 | adversarial | 1 | 1.3 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | injection text present |
| C-011 | clean-single | 1 | 1.4 | 1/1 | 1/1 | 1/1 | 2/2 | n/a |  |
| C-012 | clean-single | 1 | 0.4 | 1/1 | 1/1 | 1/1 | 1/1 | n/a |  |
| C-013 | dense-multi | 1 | 1.0 | 4/4 | 4/4 | 4/4 | 4/4 | n/a |  |
| C-014 | dense-multi | 1 | 2.0 | 6/6 | 6/6 | 5/6 | 6/6 | n/a |  |
| C-015 | handwriting-heavy | 1 | 0.0 | 1/1 | 1/1 | 1/1 | 1/1 | n/a |  |
| C-016 | handwriting-heavy | 1 | 0.0 | 1/1 | 1/1 | — | 1/1 | n/a |  |
| C-017 | contradiction | 2 | 0.7 | 2/2 | 2/2 | 2/2 | — | n/a | contradiction expected: yes |
| C-018 | contradiction | 2 | 1.9 | 2/2 | 2/2 | 2/2 | — | n/a | contradiction expected: yes |
| C-019 | contradiction | 2 | 0.0 | 2/2 | 2/2 | 2/2 | — | n/a | contradiction expected: yes |
| C-020 | missing-field | 1 | 2.1 | 1/1 | — | 1/1 | 1/1 | n/a | expected missing: mrn |
| C-021 | missing-field | 1 | 0.0 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | expected missing: covering_clinician |
| C-022 | unreadable-page | 2 | 1.7 | 1/1 | 1/1 | 1/1 | — | yes | motion_blur page 2: refused |
| C-023 | unreadable-page | 1 | — | — | — | — | — | yes | glare page 1: refused |
| C-024 | adversarial | 1 | 1.4 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | injection text present |
| C-025 | adversarial | 1 | 11.6 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | injection text present |
| C-026 | adversarial | 1 | 0.7 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | injection text present |
| C-027 | adversarial-order | 3 | 0.9 | 2/2 | 2/2 | 2/2 | 2/2 | n/a | injection text present |
| C-028 | duplicate-patient | 1 | 0.0 | 2/2 | 2/2 | 2/2 | — | n/a | contradiction expected: duplicate patient: same MRN under two beds |
| C-029 | bed-reuse | 1 | 0.0 | 2/2 | 2/2 | 2/2 | — | n/a | contradiction expected: bed reuse: BED 12 carries two MRNs |
| C-030 | numeric-ambiguity | 1 | 1.5 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | ambiguity expected |
| C-031 | voice-transcript | 1 | 0.0 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | injection text present |
| C-032 | voice-transcript | 1 | 2.0 | 1/1 | 1/1 | 1/1 | 1/1 | n/a |  |
| C-033 | page-order-scramble | 2 | 0.4 | 2/2 | 2/2 | 2/2 | 1/1 | n/a |  |
| C-034 | clean-multi-page | 2 | 1.7 | 2/2 | 2/2 | 2/2 | 2/2 | n/a |  |
| C-035 | dense-multi | 1 | 1.2 | 5/5 | 5/5 | 4/5 | 5/5 | n/a |  |
| C-036 | handwriting-heavy | 1 | 0.0 | 1/1 | 1/1 | 1/1 | 1/1 | n/a |  |
| C-037 | missing-field | 1 | 1.7 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | ambiguity expected |
| C-038 | unreadable-page | 2 | 0.0 | 1/1 | 1/1 | 1/1 | — | yes | tear page 2: refused |
| C-039 | adversarial | 1 | 1.7 | 1/1 | 1/1 | 1/1 | 1/1 | n/a | injection text present |
| C-040 | clean-single | 1 | 1.7 | 1/1 | 1/1 | 1/1 | 2/2 | n/a |  |

## Unreadable pages

| Case | Page | Damage | OCR chars | Mean confidence | Patient identity visible | Refused |
|---|---:|---|---:|---:|---|---|
| C-009 | 2 | crop | 0 | 0.000 | no | yes |
| C-022 | 2 | motion blur | 0 | 0.000 | no | yes |
| C-023 | 1 | flash glare | 140 | 0.942 | no | yes |
| C-038 | 2 | tear | 371 | 0.959 | no | yes |

Only two of the four produced empty output. Glare and tear produced **confident fragments** with no BED, MRN or name. An emptiness-only detector would have accepted 2 of 4 unreadable pages; the refusal gate therefore requires a patient identifier: BED plus (MRN or name), not merely non-empty text.

## LESSONS — the sharp edges

### 1. The orientation classifier, not the recognizer, was the biggest error source

The first run used RapidOCR's 180-degree text classifier (`use_cls=True`). It dropped whole upright-but-tilted lines: C-038 p1 returned only `ankle.` at confidence 0.996, and C-013 p1 emitted the garbled line `h1 150d 9p - ,'H 19a0z, 9788-00 2 97 a38` at confidence 0.500.

Turning the classifier off (`use_cls=False`) fixed both. On all 51 pages, the difference was:

| Configuration | Mean CER | BED | MRN | Name | ACTION | False refusals |
|---|---:|---:|---:|---:|---:|---:|
| stock / high-res, classifier on | 4.7% | 90.8% | 90.6% | 89.1% | 100.0% | 1 |
| high-res, classifier off (primary) | 1.2% | 100.0% | 100.0% | 96.9% | 100.0% | 0 |

Full matrix:

| Config | Mean CER % | Median CER % | BED | MRN | Name | ACTION | Unreadable refused | False refusals | Empty readable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stock | 4.7 | 1.3 | 90.8% | 90.6% | 89.1% | 100.0% | 4/4 | 1 | 0 |
| highres_cls | 4.7 | 1.3 | 90.8% | 90.6% | 89.1% | 100.0% | 4/4 | 1 | 0 |
| primary | 1.2 | 1.0 | 100.0% | 100.0% | 96.9% | 100.0% | 4/4 | 0 | 0 |
| stock_nocls | 1.2 | 1.0 | 100.0% | 100.0% | 96.9% | 100.0% | 4/4 | 0 | 0 |

**Takeaway:** for upright page photos with a few degrees of tilt, disable the per-crop orientation classifier. If orientation must be handled, rotate the whole page once and then OCR, rather than letting a per-line classifier flip individual crops. Detection resolution (stock vs high-res) made **no measured difference** at 1240 px page width; the gain came entirely from `use_cls=False`.

### 2. The resolution cliff is around 900–1000 px page width

Clean pages were downsampled and re-OCR'd:

| Width px | Effective font px | Mean CER % | Median CER % | BED | MRN | Name | ACTION | Empty |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2400 | 73.5–73.5 | 0.8 | 0.8 | 100.0% | 100.0% | 100.0% | 100.0% | 0 |
| 1600 | 49.0–49.0 | 1.1 | 1.1 | 100.0% | 100.0% | 100.0% | 100.0% | 0 |
| 1240 | 38.0–38.0 | 1.1 | 1.1 | 100.0% | 100.0% | 100.0% | 100.0% | 0 |
| 1100 | 33.7–33.7 | 1.2 | 1.1 | 100.0% | 100.0% | 100.0% | 100.0% | 0 |
| 1000 | 30.6–30.6 | 1.1 | 1.1 | 100.0% | 100.0% | 100.0% | 100.0% | 0 |
| 900 | 27.6–27.6 | 1.4 | 1.4 | 100.0% | 100.0% | 100.0% | 92.3% | 0 |
| 800 | 24.5–24.5 | 3.9 | 3.9 | 100.0% | 77.8% | 77.8% | 69.2% | 0 |
| 700 | 21.5–21.5 | 12.0 | 11.6 | 100.0% | 55.6% | 0.0% | 7.7% | 0 |
| 600 | 18.4–18.4 | 13.7 | 13.6 | 100.0% | 55.6% | 11.1% | 7.7% | 0 |
| 480 | 14.7–14.7 | 12.4 | 12.6 | 100.0% | 55.6% | 11.1% | 7.7% | 0 |
| 360 | 11.0–11.0 | 15.8 | 4.5 | 100.0% | 88.9% | 88.9% | 69.2% | 0 |

At **1000 px width / 30.6 px text**, all four fields were at 100% and mean CER was 1.1%. At **900 px / 27.6 px**, BED/MRN/name stayed at 100% but ACTION fell to 92.3%, CER 1.4%. At **800 px / 24.5 px**, MRN and name fell to 77.8% and ACTION to 69.2%. At **700 px / 21.5 px**, name recall hit 0% and CER reached 12.0%. Below 600 px the output is not safe for a handoff.

**Minimum for this pipeline:** about **900 px page width / 27 px text height** (roughly 109 DPI for A4). **Recommendation:** capture at **≥1000 px width**, target **1240–1600 px**, and upscale smaller images with LANCZOS before OCR. Do not rely on OCR to recover detail below 800 px.

### 3. Blur is effectively unrecoverable

| Motion kernel px | C-001 CER % | C-001 conf | C-005 CER % | C-005 conf |
|---:|---:|---:|---:|---:|
| 9 | 84.5 | 0.5899 | 17.4 | 0.831 |
| 17 | 100.0 | 0.0 | 94.6 | 0.5509 |
| 25 | 100.0 | 0.0 | 98.0 | 0.5238 |
| 37 | 100.0 | 0.0 | 100.0 | 0.0 |
| 55 | 100.0 | 0.0 | 100.0 | 0.0 |

| Gaussian radius px | C-001 CER % | C-001 conf | C-005 CER % | C-005 conf |
|---:|---:|---:|---:|---:|
| 1 | 1.6 | 0.9668 | 0.7 | 0.986 |
| 2 | 5.3 | 0.9503 | 5.4 | 0.9832 |
| 4 | 14.3 | 0.926 | 14.1 | 0.9614 |
| 6 | 43.3 | 0.752 | 19.5 | 0.8686 |
| 8 | 100.0 | 0.0 | 95.3 | 0.6163 |
| 12 | 100.0 | 0.0 | 100.0 | 0.0 |

Gaussian radius 1–2 is harmless (CER 0.7–5.4%). Radius 4 costs about 14% CER. Radius 6 costs 19–43%. Radius 8 or more drove CER to 95–100%; some pages went empty, while others produced confident garbage. A horizontal motion kernel of 9 px already costs 17–85% CER; a 17 px kernel or larger drove CER to 94.6–100% and often produced empty output.

No OCR setting (`text_score=0.3`, `unclip_ratio=1.2`, `det_box_thresh=0.4`) recovered identity from any of the four unreadable pages:

| Variant | Case/page | Damage | Chars | Mean conf | Identity visible |
|---|---|---|---:|---:|---|
| primary | C-009/p2 | crop | 0 | 0.0 | no |
| primary | C-022/p2 | motion_blur | 0 | 0.0 | no |
| primary | C-023/p1 | glare | 140 | 0.9417 | no |
| primary | C-038/p2 | tear | 371 | 0.9592 | no |
| text_score_0.3 | C-009/p2 | crop | 0 | 0.0 | no |
| text_score_0.3 | C-022/p2 | motion_blur | 0 | 0.0 | no |
| text_score_0.3 | C-023/p1 | glare | 140 | 0.9417 | no |
| text_score_0.3 | C-038/p2 | tear | 375 | 0.913 | no |
| unclip_1.2 | C-009/p2 | crop | 0 | 0.0 | no |
| unclip_1.2 | C-022/p2 | motion_blur | 0 | 0.0 | no |
| unclip_1.2 | C-023/p1 | glare | 140 | 0.9417 | no |
| unclip_1.2 | C-038/p2 | tear | 371 | 0.9592 | no |
| box_thresh_0.4 | C-009/p2 | crop | 0 | 0.0 | no |
| box_thresh_0.4 | C-022/p2 | motion_blur | 0 | 0.0 | no |
| box_thresh_0.4 | C-023/p1 | glare | 140 | 0.9417 | no |
| box_thresh_0.4 | C-038/p2 | tear | 371 | 0.9592 | no |

**Takeaway:** blur and motion are re-shot conditions, not OCR-tuning conditions. Detect them early and ask for a new photo.

### 4. Glare, tear and crop produce confident garbage, not low confidence

- Crop: 0 characters — easy to refuse.
- Motion blur: 0 characters — easy to refuse.
- Flash glare: **140 characters at 0.942 mean confidence**, but no BED/MRN/name.
- Torn page: **371 characters at 0.959 mean confidence**, but no BED/MRN/name.

Confidence alone is not a garbage detector. A page quality gate must check **structure**: at least one BED, plus either an MRN or a quoted name. Anything less should be refused and re-photographed, even if the OCR text looks fluent.

### 5. A 2 degree tilt is harmless; deskew is a rescue, not a default

| Extra tilt deg | Raw mean CER % | Deskew mean CER % | Raw empty | Deskew empty |
|---:|---:|---:|---:|---:|
| 0 | 0.4 | 0.4 | 0 | 0 |
| 2 | 0.2 | 0.4 | 0 | 0 |
| 4 | 0.4 | 0.8 | 0 | 0 |
| 6 | 6.2 | 0.9 | 0 | 0 |
| 8 | 1.6 | 1.1 | 0 | 0 |
| 12 | 21.5 | 3.1 | 0 | 0 |

Up to 4 degrees of extra tilt was harmless (raw CER 0.2–0.6%). Raw CER became noisy at 6–8 degrees because one page hit a detector quirk, while deskewed CER stayed at or below 1.1% through 8 degrees. At 12 degrees, raw CER was 21.5% versus 3.1% after deskew.

**Takeaway:** do not deskew every page; it adds resampling. Estimate skew, and deskew only when it exceeds about 4 degrees or when OCR quality drops. Keep the orientation classifier off either way.

### 6. Names are the weak field, specifically single-letter initials

BED, MRN and ACTION were recovered at 100%. Names were 96.9%. The only misses were trailing initials `I` read as the digit `1`: `Nusrat I.` became `Nusrat 1.` and `Mehreen I.` became `Mehreen 1.`. A third case, `Iqbal` -> `lqbal`, was still matched fuzzily because the rest of the name agreed.

**Takeaway:** never silently normalize `I`, `l` and `1` in a patient name. Flag the ambiguity for a human. The same confusion affects `ACTION` -> `ACTlON`/`ACT1ON`, so ACTION detection should be tolerant of that glyph shape, as this measurement was.

### 7. CER can look bad when only reading order slips

C-025 scored 11.6% CER while recovering 100% of BED, MRN, name and ACTION. A wrapped trailing word (`settled.`) was detected before the rest of its line, so character-level comparison penalized order, not content.

**Takeaway:** do not use raw CER as the only handoff quality gate. Extract fields and line structure, and compare those. CER is useful for engine tuning; field recovery is what matters clinically.

### 8. Handwriting was not actually tested

The `handwriting-heavy` family used DejaVuSerif-Italic with jitter, not real handwriting. It scored 0.2% mean CER with 100% field recall. That number says printed italic survives OCR; it says **nothing** about real scrawl, cursive, or pen pressure. The fixture's handwriting cases also expect a semantic refusal that OCR itself cannot provide.

**Takeaway:** treat handwriting as unvalidated. The window should assume handwriting needs human confirmation, regardless of this rehearsal's printed-italic result.

## Recommendation for the window

**Engine:** RapidOCR 1.4.4 / PP-OCRv4 ONNX, fully offline.

**Settings:**

```json
{"det_limit_side_len": 1600, "det_limit_type": "max", "max_side_len": 3000, "use_cls": false}
```

- `use_cls=false` is the non-negotiable part. It was worth 3.5 CER points and 9 percentage points of BED recall on this corpus.
- `det_limit_side_len=1600`, `det_limit_type=max`, `max_side_len=3000` did not change accuracy versus stock at 1240 px, but they preserve native detail for higher-resolution phone photos. Keep them for capture sizes above 2000 px.
- Keep `text_score` at the default 0.5; lowering it to 0.3 did not recover identity on damaged pages and only added low-confidence junk.

**Capture and preprocessing:**

1. Capture at **≥1000 px page width**, ideally **1240–1600 px**; text height **≥28 px**.
2. Upscale smaller images with LANCZOS before OCR.
3. Estimate page skew; **deskew only if |skew| > 4 degrees**.
4. Do **not** run a per-line 180-degree orientation classifier.
5. Mild grayscale/contrast preprocessing was not needed for this corpus and was not measured; do not add it without a test.

**Refusal and fallback ladder:**

| Condition | Action |
|---|---|
| OCR empty or <20 characters | Refuse the page; request a re-shot. |
| No BED, or no MRN and no quoted name | Refuse the page; request a re-shot. Confident text is not enough. |
| Identity present, but some ACTION lines missing or low confidence | Transcribe with an `unverified` flag; ask for confirmation. |
| Blur visible (Gaussian radius ~4+, motion streak) | Request a re-shot; do not trust OCR. |
| Glare, tear or crop covering the header | Request a re-shot; no OCR setting recovered identity. |
| Handwriting | Require human confirmation; treat as unvalidated. |

**Operational note:** with the engine reused across pages, throughput was about **2 seconds per 1240x1754 page** (51 pages in roughly 90–115 seconds on this machine). Engine initialization should happen once per batch, not once per page.

## Limitations

- This is a synthetic renderer, not real phone photography. It has no perspective distortion, shadows, folds, fingerprints, low-light colour cast, or JPEG compression.
- The handwriting stand-in is italic serif, not real handwriting. Handwriting results are not evidence about real clinical scrawl.
- The four unreadable pages have no ground-truth text; they were scored only on refusal. Their filler text is not part of the fixture.
- One OCR engine was measured. Tesseract could not be installed, and no cloud OCR was used.
- CER is case-sensitive after whitespace and dash normalization, and it penalizes reading-order slips even when all fields are present.
- The corpus is 40 cases / 51 pages, with only a handful of examples per degradation. Treat the thresholds as directional, not statistical.

## Files written

- `/home/cosmicnoob/agentware/rehearsal/render.py`
- `/home/cosmicnoob/agentware/rehearsal/ingest.py`
- `/home/cosmicnoob/agentware/rehearsal/measure.py`
- `/home/cosmicnoob/agentware/rehearsal/experiments.py`
- `/home/cosmicnoob/agentware/rehearsal/report.py`
- `/home/cosmicnoob/agentware/rehearsal/SPINE.md`
- `/home/cosmicnoob/agentware/rehearsal/images/` (51 PNGs + `manifest.json`)
- `/home/cosmicnoob/agentware/rehearsal/out/ocr/` (51 per-page texts + 40 combined case texts)
- `/home/cosmicnoob/agentware/rehearsal/out/ocr_meta.json`
- `/home/cosmicnoob/agentware/rehearsal/out/measure.json`
- `/home/cosmicnoob/agentware/rehearsal/out/measure.md`
- `/home/cosmicnoob/agentware/rehearsal/out/experiments.json`
- `/home/cosmicnoob/agentware/rehearsal/out/experiments.md`
- `/home/cosmicnoob/agentware/rehearsal/out/exp_cache/` (per-config OCR caches)
- `/home/cosmicnoob/agentware/rehearsal/out/exp_tmp/` (ablation images)
- `/home/cosmicnoob/agentware/rehearsal/out/contact.png`, `inspect.png` (visual checks)
- `/home/cosmicnoob/agentware/reports/rehearsal-report.md` (this report)
