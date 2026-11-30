# Preprocessing Ladder on True Progress Notes (Bounded Test C)

Engine: rapidocr-onnxruntime 1.4.4 / PP-OCRv4 ONNX, **frozen** `PRIMARY_CONFIG`
(`det_limit_side_len=1600, det_limit_type=max, max_side_len=3000, use_cls=False`).
Pages: the 17 visually audited true progress notes (ordinals
2, 4, 12, 14, 18, 19, 23, 26, 27, 28, 30, 32, 33, 34, 36, 38, 39 in sorted-filename order).

Ladder: V0 raw as-is; V1 grayscale + autocontrast; V2 V1 + crop to content bbox
(non-white pixels, 3% margin); V3 V2 + upscale to ~2400 px width; V4 V3 +
UnsharpMask(radius=2, percent=120).

Privacy: aggregate numbers only. Preprocessed images and per-page OCR text stay
under `rehearsal/out/preprocess/` (v0/ … v4/, one PNG + TXT per page).

## Results (n = 17 per variant)

| Variant | Chars mean | Chars median | Conf mean | MR labeled | Quoted name | Loose 7–8 digit (pages / hits) | Secs/page mean | Secs/page max |
|---|---|---|---|---|---|---|---|---|
| V0 raw (baseline) | 436.4 | 372 | 0.760 | **0 / 17** | **0 / 17** | 4 / 5 | 4.66 | 7.29 |
| V1 gray + autocontrast | 432.5 | 350 | 0.766 | **0 / 17** | **0 / 17** | 4 / 5 | 4.13 | 5.95 |
| V2 V1 + content crop | 432.5 | 350 | 0.766 | **0 / 17** | **0 / 17** | 4 / 5 | 4.00 | 5.50 |
| V3 V2 + upscale 2400 px | 432.5 | 350 | 0.766 | **0 / 17** | **0 / 17** | 4 / 5 | 4.03 | 5.49 |
| V4 V3 + sharpen | 429.5 | 340 | 0.768 | **0 / 17** | **0 / 17** | 4 / 7 | 4.28 | 7.02 |

Verifier rules (frozen): MR = `MRN`/`MR NO` + optional punctuation + 2–3 digits +
dash + 4–5 digits, case-insensitive; quoted name = apostrophe-wrapped
`Firstname X.` pattern; loose = standalone 7–8 digit numbers (date-like ones excluded).

## Observations

1. **No variant recovers identity.** MR-labeled and quoted-name stay 0/17 across
   the entire ladder; loose 7–8-digit counts are flat (4 pages everywhere; V4
   adds 2 extra hits on already-loose pages, none labeled).
2. **V2 and V3 are no-ops on this corpus.** The photos are dim paper filling
   90–100% of the frame on a dark desk: the non-white bbox covers the full image
   (area_frac = 1.0 on all 17 pages), and every page is already ≥ 2400 px wide
   (3072 or 4080), so V2/V3 metrics are bit-identical to V1.
3. **V1 is the only real change** (grayscale + autocontrast): conf +0.006 vs
   baseline, ~11% faster (4.13 vs 4.66 s/page), at a small cost in captured
   text (median 350 vs 372 chars).
4. **Runtime is bounded and well under budget:** all variants max out at
   7.29 s/page; the full 85-run ladder completed in ~6 minutes wall clock.

## VERDICT

Best variant: **V1 (grayscale + autocontrast)** — it is the cheapest step that
matches the best mean confidence of the ladder (0.766 vs 0.760 baseline) and runs
~11% faster than raw, while V2/V3 add nothing (no-op on this corpus) and V4's
extra loose hits come with fewer captured characters.

However, the decisive finding is negative: **identity recovery does not move at
all.** MR-labeled stays **0 of 17 (versus 0 of 17 baseline)** and quoted-name
stays **0 of 17 (versus 0 of 17 baseline)** on every variant. Preprocessing is
not the bottleneck — the frozen RapidOCR config either detects no recognizable
label/text regions for identity on these dim photos, or the recognition output
never matches the verifier patterns regardless of contrast, crop, scale, or
sharpening. Further gains must come from elsewhere (capture quality, det/rec
config, or a different engine), not from this ladder.

Secs/page: **yes, stayed under 15 s** on every variant and page (max 7.29 s).
