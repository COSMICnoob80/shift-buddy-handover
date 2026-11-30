# Real-capture handwriting validation

Aggregate-only report. Generated from photographed ward paperwork that is
kept locally and read-only; no patient text, name, MRN or bed number
appears anywhere in this document.

- Engine: **rapidocr-onnxruntime 1.4.4 / PP-OCRv4 ONNX**, fully offline.
- Frozen config: `det_limit_side_len=1600`, `det_limit_type=max`, `max_side_len=3000`, `use_cls=false`.
- Stability config: same limits with `use_cls=true` (the only single-variable change the window can toggle).
- Corpus: 40 hashed JPG pages, phone-camera resolution, no EXIF.
- Classification rules: identical predicates to `phone-harvest/classify.py`.

## Pages per class

| Class | Pages | Share |
|---|---:|---:|
| PROGRESS | 0 | 0.0% |
| FOLDER | 8 | 20.0% |
| SHIFA_DOC | 13 | 32.5% |
| OTHER | 19 | 47.5% |

## OCR yield

- Empty pages (no text detected): **0/40**
- Mean characters per page: **852.8**
- Character distribution: min 14 / p25 200 / median 699 / p75 1129 / max 3045 / mean 853
- Total text lines detected: 2052
- Page confidence: min 0.652 / p25 0.773 / median 0.873 / p75 0.948 / max 0.979 / mean 0.855

### Confidence distribution (page-mean)

| Confidence | Pages |
|---|---:|
| 0.90+ | 16 |
| 0.80-0.90 | 12 |
| 0.70-0.80 | 9 |
| 0.60-0.70 | 3 |
| <0.60 | 0 |

## Identity signal detection

| Signal | Pages | Share |
|---|---:|---:|
| MR-like 7-8 digit pattern (label or loose) | 12 | 30.0% |
| Strict MR-labeled pattern only | 4 | 10.0% |
| Date pattern present | 20 | 50.0% |
| Quoted-name pattern present | 5 | 12.5% |

## Structural refusal rule

Rule under test: **refuse when no MR-like number AND no quoted-name pattern**.

- Pages refused: **27/40 (67.5%)**
- Pages accepted: 13/40 (32.5%)

| Class | Pages | MR detected | Refused | Median conf | Median chars |
|---|---:|---:|---:|---:|---:|
| PROGRESS | 0 | 0 | 0 | — | — |
| FOLDER | 8 | 8 | 0 | 0.876 | 966 |
| SHIFA_DOC | 13 | 1 | 11 | 0.934 | 823 |
| OTHER | 19 | 3 | 16 | 0.853 | 222 |

## Stability (frozen vs use_cls=true)

Agreement is per-page text similarity between the two OCR passes.

- Agreement distribution: min 0.140 / p25 0.856 / median 0.958 / p75 0.998 / max 1.000 / mean 0.873
- Pages below 60% agreement (unreliable): **4/40**
- Alternate config empty pages: 0/40
- Alternate config confidence: min 0.707 / p25 0.801 / median 0.878 / p75 0.947 / max 0.979 / mean 0.869

Low-agreement pages (ordinal ids, sorted order):

- `P27`
- `P32`
- `P34`
- `P39`

## LESSONS

**Does real handwriting survive the frozen config?** Partly. 40/40 pages produced text at a mean page confidence of 0.86 (median 0.87). The engine is not returning blanks, so the detector finds ink on nearly every page. What it recovers, however, is short and noisy: a median of 699 characters across 40 photographed pages, which is well below what a full ward note should hold. Cursive, cramped or low-contrast ink is being flattened into isolated words and digits.

**What breaks.** Identity is the weak point. An MR-like 7-8 digit string was found on 12/40 pages (30%), but only 4/40 matched a strict MR label -- many of the rest are loose digit runs that could be dates, bed numbers or true MRs, so the loose rule over-counts. Dates were found on 20/40. Quoted-name patterns appeared on only 5/40 pages, because handwritten notes rarely wrap a name in quotes. The net effect: the structural refusal rule fired on 27/40 pages (68%), which is safe but blunt -- it will also refuse genuine progress notes that carry no MR and no quoted name. Classification leaned toward OTHER (19/40), with 0/40 PROGRESS pages; the keyword predicates tuned on synthetic text do not transfer cleanly to real page furniture.

**Stability.** Toggling only `use_cls` moved per-page agreement to a mean of 0.87 (median 0.96); 4/40 pages (10%) fell below 60%. Those pages are the ones the window must not trust: the same ink yields materially different text depending on a single orientation flag, so any downstream field extraction on them is a coin toss.

**What the window needs to handle.** (1) Treat low agreement as a first-class `unreadable` signal, not just an orientation setting; re-run or escalate those pages to a human. (2) Do not rely on quoted names or strict MR labels for the accept/refuse gate on real handwriting -- require an explicit human confirmation when neither a labeled MR nor a clearly structured header is found. (3) Present confidence per page, because high mean confidence here still coexists with short, clinically incomplete text. (4) Keep the raw OCR output local and unshared; only aggregate counts should leave the device, as this report does.
