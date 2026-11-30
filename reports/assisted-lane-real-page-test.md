# Assisted lane — first real-page masked test (P27, 25 Nov 2026)

Operator-authorized single-page run. Page drawn at random from the organized 40-page
shelf: P27 (`b516af7f...`), one of the four hardest pages — the two OCR configs agreed
less than 60% on it, local OCR recovered zero identity, and it was refused.

## The pipeline that ran (all local steps, then one authorized send)
1. Local OCR (frozen config): 58 text regions in 7.0 s. Machine-detectable identity
   fields on the page: **0** (consistent with the isolation findings).
2. Deterministic mask: top 12% letterhead strip blacked out + identity-pattern blackout
   by coordinates (none needed on this page).
3. Leak check on the masked image: **0 identity patterns visible**.
4. One authorized send of the masked image to the operator's provider vision.
5. Transcription returned; post-hoc leak audit performed.

## Result
- **Legibility: "most"** of a page local OCR could not read at all. Worst zone: bottom.
- **Verbatim discipline held:** `[?]` marks used for illegible words; drug names NOT
  guessed or normalized (an ambiguous name is recorded with `[?]`, a dose marked
  `[dose illegible]`); crossed-out entries marked as crossed-out; printed form text
  distinguished from handwriting.
- Clinical content recovered includes consult requests, symptom notes, a discharge/
  titration plan (iron studies, a dose increase, several medications with doses and
  frequencies — one ambiguous drug name left as `[?]`).
- **Identifier audit: NO patient identifier leaked.** Clinician identifiers DID: doctor
  names, an internal extension, a staff number, signature scribbles — all in the
  handwriting body, invisible to local OCR, therefore un-maskable in advance.

## What this proves and what it changes
1. The assisted lane **works on real data**: a page the unattended path must refuse can
   be resolved by one human tap + one masked send, with verbatim discipline intact.
2. The residual risk is now MEASURED, not hypothetical: the leak class is
   **clinician-side** (names/extensions/signatures), not patient-side. The design answer
   stands: the human sees the crop before tapping (informed per-page consent), the
   transcription pass self-reports leaks, and the audit records the leak class next to
   `resolved_by: human`.
3. For the demo: this is the gap-resolution moment — refused page → crop → tap →
   human-confirmed fields in the handoff, with the leak class honestly logged.

Raw artifacts: rehearsal/out/mask/ (mask script, masked image, mask_report.json — local
only). Entry repo changes: SAFETY.md assisted-mode section updated with the measured
residual risk. No patient text is reproduced in this report.
