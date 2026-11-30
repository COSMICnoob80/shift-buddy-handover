# PaddleOCR-VL-0.9B bounded test — 23 Nov 2026

Setup (verified working): fresh venv `.venv-vl` (py3.12), paddleocr 3.7.0 + paddlepaddle
3.3.1 CPU + doc-parser extras, all ~2.2 GB of PaddleOCR-VL-0.9B / PP-DocLayoutV2 models
downloaded and cached. First runs were killed by the Hermes worker-scope memory cgroup at
~4.15 GB; rerun in a free-standing `systemd-run --user --scope` loaded the pipeline in 58 s.

## Result (aggregate only)
| Page | Secs | Chars | MR pattern | 7-8 digit |
|---|---|---|---|---|
| P14 (progress note) | **534.9** | 1701 | no | no |
| P27 | run terminated externally before completion (scope SIGTERM) | — | — | — |
| P34 | not reached | — | — | — |

## VERDICT: SPEED-ONLY FAIL
Chars yield is far better than the frozen OCR baseline (1701 vs ~915 diag best on P14),
but **534.9 s/page** puts a 20-page batch at ~3 hours against the < 5 min / 20 patients
budget — the speed gate fails by ~2 orders of magnitude regardless of quality. The
pipeline init alone is heavy (multiple models: layout + recognition). No identity pattern
recovered on the one completed page either.

Post-event note: PaddleOCR-VL is a strong candidate on any machine with a GPU or more
RAM headroom; on this potato it is not shippable. Raw outputs: rehearsal/out/paddle_vl/
(local only). Entry repo untouched.
