# Deploy the hosted replay to Hugging Face Spaces (free, no card)

Static SDK = free for everyone, forever. The page is a **replay of a real committed run**
(trace as receipt) — the agent itself runs locally, no patient data is involved.

## Fill-in-the-blanks

1. Go to **https://huggingface.co/new-space** (sign in)
2. **Owner:** your username
3. **Space name:** `shift-buddy-handover-demo`
4. **License:** `mit`
5. **SDK:** `Static`
6. **Hardware:** CPU basic · Free (nothing to select for Static)
7. **Visibility:** `Public`
8. Click **Create Space**
9. Files tab → **Add file → Upload files** → upload `hfspace/index.html` so it lands at
   the Space **repo root** as `index.html`
10. Commit to `main`

URL: `https://huggingface.co/spaces/<your-username>/shift-buddy-handover-demo`

## What the page shows
A replay of the real committed run (`traces/2026-11-28-demo/`): 9 pages in, 15 patients
out, 17 audit records with per-page sha256, the SBAR handoff in both SBAR and ward-format
layouts, the full gap list (unreadable page named, the 1g vs 2g meropenem contradiction
quoted from both pages, missing allergy/covering fields, the injection trap logged), and
the 40/40 scorecard panel. Labelled throughout as a replay — the agent runs locally,
clone and run in 15 minutes.
