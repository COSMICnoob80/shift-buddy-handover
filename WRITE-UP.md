# Write-up draft — Agentware 2026 (publish by Dec 7, 18:00 UTC)

Post title: **The page we refused: building a handover agent that won't guess**

*(Publish on dev.to or a blog; tag Hackathon Raptors; credit FileClerk as sponsor with
the required link; repo: https://github.com/COSMICnoob80/shift-buddy-handover; the honest
failure is the heart of the piece. Two credit-line variants below — pick one verbatim.)*

---

On a hospital ward, the night handover often lives on paper: crossed-out doses, a phone
number in the margin, an action someone meant to chase. I'm a medical officer; I've been
the person holding that scrap of paper at 8 AM. For Agentware 2026 (72 hours, solo) I
built **Shift Buddy**: photographs of paper notes go into a watched folder, and — with
nobody at the keyboard — the agent writes a structured SBAR handoff where **every line
ends in the page it came from**, a gap list naming everything it could not read, and an
audit trail a consultant can replay. It runs on one machine, standard library only, no
network, with a kill switch that halts a run mid-flight in well under a second —
0.04–0.15 s across repeated measurements, 0.11 s in the filmed demo.

**The failure we designed for**

The hardest pages on a ward are not printed forms — they're handwriting. We measured it
before writing code: our OCR engine reads printed pages at 1.2% character error, but on
17 real photographed progress notes it recovered **zero patient identities** and produced
a median 372 characters of plausible-looking fragments per page. That's the worst kind of
failure: fluent enough to trust, too broken to be safe. We tested every local alternative
we could — a 2B vision model, a 580M OCR specialist, a 0.9B document model, a
preprocessing ladder — five lanes, all closed with numbers, not opinions: the vision
models recovered 0/17 patient identities on real photographed notes, the document
model needed 308 seconds for one page, the preprocessing ladder raised character
errors instead of lowering them. (Every measurement is in the repo's reports/ folder.)

So v1 does something unglamorous on purpose: **it refuses the page by name and lists it
in the gap list instead of guessing.** A dose it can't parse stays blank. Two pages that
disagree are both quoted. The verifier then re-reads the composed prose and fails the run
if any value in it is absent from the parsed facts — the agent grades its own homework.
Our own 40-case eval pack (27 cases deliberately broken; sources committed in evals/)
scores 40/40 — zero hallucinations, six contradictions caught, seven injections
ignored. The organisers' official 20-file trap pack scores 18/20 held, and we report
the two failures ourselves: both benign control files, refused because this is a
single-purpose agent (tests/trap-pack/RESULTS.md, trace committed). "Zero
hallucinations" is measured by the verifier — which is why the next section, about the
hole we found in that verifier, matters.

**What a kill switch owes you**

One press stops the run mid-flight in 0.08–0.15 s: the queue drops, nothing partial is
written, and the audit keeps every entry up to the stop — including the press itself.
We filmed that on camera, because a safety story you can't watch is a claim.

**The trap that got through — and the guardrail we added at hour ~60**

The scariest bug in this project was not an OCR failure. It was in the component whose
entire job is to catch exactly this class of bug. But the verifier graded against
**one global token set**: every token
from every page, pooled together. A verifier that asks "does this value exist somewhere
in the run?" cannot answer "is this value on *this patient's* page?".

An independent audit (a different model family, adversarial brief, no access to our
intentions) found it and reproduced it: prose about Bed 01 citing page 1 could carry
Bed 02's `2g` dose and pass `verify()` cleanly, because `2g` existed *somewhere* in the
run. In a handover document, that is not a cosmetic bug — a cross-patient dose in the
wrong SBAR is the exact harm the tool exists to prevent.

The guardrail: the allowlist is now **scoped per page**. A citation `[p. 1]` validates
only against page 1's tokens. We added a regression test that fails on the old code,
and the whole guardrail suite went from 50 to 52 tests, with a fresh scorecard run
committed showing the quoted numbers still reproduce.

The lesson we'd hand another builder: **grade your grader with a stranger.** Two
independent audits of the same repo — same day, different model families, no shared
notes — scored it 7.5/10 and 5.5/10 and disagreed in useful places. The harsh one found
the bug the kind one missed. An agent that refuses to guess is only as safe as the
check that keeps it honest, and the check needs its own adversarial reviewer.

**The near miss we also report**

v1 does not read handwriting. The gap list turns that from a silent weakness into a
work queue: each refused page is named, and a human resolves it through an opt-in
assisted lane — verbatim transcription, identity lines redacted before anything leaves
the machine, logged as human-confirmed, never machine-decided. We measured the residual
risk of that lane on a real page: no patient identifier leaked, but clinician names and
an internal extension written in the body could not be pre-masked, because finding them
requires reading them. That measurement, and the design that grew from it, is the part
we'd most like other medical-tool builders to steal.

**Run it yourself:** clone the repo, follow the README — four commands, ~20 seconds, no
API keys, no network. The demo video is one real unattended run, and the trace is
committed as the receipt.

*This write-up is part of the Agentware 2026 hackathon write-up challenge, sponsored by
FileClerk: https://fileclerk.co.uk/*

Repo: https://github.com/COSMICnoob80/shift-buddy-handover · Live console:
https://shift-buddy-handover.onrender.com · Static receipt:
https://huggingface.co/spaces/COSMICnoob80/shift-buddy-handover
