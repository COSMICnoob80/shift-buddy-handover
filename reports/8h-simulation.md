# 8-HOUR COMPRESSED SIMULATION — Agentware dry run (19 Nov 2026)

Phase 3's last task: run the 72-hour event compressed into 8 hours and time each block
honestly. Product code cannot be written pre-window, so this simulates the ORCHESTRATION
and uses the two rehearsals as measured proxies for the build blocks. Every number is
labelled **measured** (actually timed on this machine) or **estimated** (from rehearsal
evidence). Machine: i5-1235U, 15 GB RAM, no GPU, 22 GB free disk.

## Measured anchors (real, this machine)
| What | Time | Source |
|---|---|---|
| Clean clone of the entry repo | **2.5 s** (772 KB, 18 files) | timed 19 Nov |
| Soldier dispatch probe (auth + first turn) | **58 s** | run1 probe |
| Full synthetic rehearsal: render 51 pages + OCR + measure + experiments + report | **40.1 min** | run1 |
| Real-capture run: 40 pages OCR + classify + measure + stability | **12.2 min** | run2 |

## The compressed calendar (8 h active; sleep blocks excluded as in the real plan)
| Block | Compressed | Real-plan equivalent | Basis | Risk |
|---|---|---|---|---|
| Read Trap Pack, no code | 0:00–0:40 | Fri 23:00–24:00 | measured: reading is the gate, not coding | low |
| Repo init + one ugly end-to-end path | 0:40–2:00 | Fri 23:00–03:00 | estimated from rehearsal1 (40 min for a full render→OCR→measure cycle); a hardcoded skeleton is faster | medium — must resist polishing |
| Three soldier lanes (ingest / structure / guardrails), parallel, disjoint files | 2:00–4:00 | Sat 11:00–23:00 | measured: one lane ≈ 12–40 min; 3 parallel + verification ≈ 1–2 h | **quota** — width ≤ 3, one idea per dispatch |
| Trap-pack hardening + kill switch + audit + monitoring | 4:00–5:30 | Sun 08:00–22:00 | estimated; the 20 broken fixtures are the test set | medium |
| Demo recording, one continuous take | 5:30–6:30 | Mon 05:00–15:00 | estimated; DEMO-SCRIPT.md is shot-by-shot | **build demo early, not last** |
| Submission package: repo public, clean-clone test, traces + tests committed | 6:30–7:30 | Mon 15:00–20:00 | measured clone 2.5 s; README run-through is the unknown | low |
| Buffer | 7:30–8:00 | Mon 20:00–23:00 | never submit in the last hour | — |

## Where the plan breaks (honest findings)
1. **CPU-only narrative inference is the speed risk.** No GPU. A 3–4B GGUF at Q4 on this
   CPU is roughly 5–15 tokens/s; a 20-patient handoff could take many minutes. The SPEC
   threshold is < 5 min for 20 patients. **Mitigation already designed:** the templated
   fallback (ARCHITECTURE §5) — correct-and-plain beats fluent-and-slow. The simulation
   says: default to templated composition, use the model only if it proves fast enough.
2. **Disk is 91% full (22 GB free).** A vision-model lane (2–3 GB) fits but leaves little
   headroom; do not download multiple candidate models. Pick one, test, delete the rest.
3. **Soldier quota is the real clock.** Rehearsal lanes ran 12–40 min each; the window's
   3-lane block is feasible, but a 13-agent sprawl burns quota with zero results (Speed
   Demon measured case). Width ≤ 3, deterministic verification between dispatches.
4. **The first hour is a reading gate, not a coding sprint.** Both rehearsals confirm the
   value of pre-built fixtures + frozen config: kickoff starts with dispatch, not tuning.

## Verdict
The 72-hour plan survives compression. The two things that would actually sink it — slow
CPU inference and soldier-quota sprawl — both have pre-approved mitigations (templated
fallback; width-3 doctrine). No new scope is needed. The handwriting question is the only
open product decision, and it is being settled by evidence (BRIEF3 + the vision-options
research), not by guessing.
