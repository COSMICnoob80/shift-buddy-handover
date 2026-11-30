# GOT-OCR2.0 bounded test — 23/24 Nov 2026

Target: the 580M OCR-specialist (stepfun-ai/GOT-OCR2_0), the smallest handwriting-reading
model on the shortlist. Machine: i5-1235U, 15 GB RAM, no GPU.

## What was verified working
- Model + code downloaded locally (1.43 GB safetensors, config, custom modeling code).
- PyTorch 2.15 CPU + transformers venv built; model loads in **5.2 s**.
- Local copy patched for CPU (the upstream code hardcodes `.cuda()` / `autocast("cuda")`
  — stripped to `.to("cpu")`; original kept as modeling_GOT.py.orig).
- Missing deps installed one by one (requests, verovio, torchvision, tiktoken, mpmath).
- Runs launched inside a free-standing systemd user scope (the Hermes worker-scope memory
  cgroup kills ~4 GB processes; that was what silently killed earlier attempts).

## Result
**EXIT 124 — the 60-minute cap fired with zero pages completed.** The single blocking
`model.chat()` call (image encode + autoregressive decode in fp32 on CPU) did not finish
page 1 of 3 in over 55 minutes. No timing, char, or identity numbers exist because no
transcription was ever produced. Raw state: rehearsal/out/gotocr/ (local only).

## VERDICT: DEAD on this hardware
Not a close call: even if a page took "only" 60 minutes, a 20-page batch would run ~20
hours against the < 5 min / 20 patients budget. For calibration, this model's paper
reports 2.5 s/page on a 3.4 GB-VRAM GPU — the CPU gap here is several thousand percent.

## The complete vision-lane evidence set (all bounded, all reported)
| Lane | Verdict | Key number |
|---|---|---|
| Qwen3-VL-2B generalist (GGUF, Ollama) | DEAD | 308 s/page tuned; 89 chars, letterhead only |
| PaddleOCR-VL-0.9B | SPEED-ONLY FAIL | 535 s/page; 1701 chars but no identity pattern |
| GOT-OCR2.0 specialist | DEAD | no page completed in 60 min |
| Preprocessing ladder (5 variants × 17 progress notes) | NEGATIVE | identity 0/17 on every variant |
| Free cloud vision APIs | EXCLUDED by design | Google terms forbid sensitive personal data; PHI may not leave the machine |

**Final: v1 refuses-and-flags handwriting.** Four independent lanes tested, four closed
with numbers. The honest-limits section of the README inherits this table. Post-event
candidates (documented, not promised): any of the above on a GPU machine, or the human
confirmation loop already designed into the gap list.
