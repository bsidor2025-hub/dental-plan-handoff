# Verified Treatment-Plan Handoff for a Dental Practice

[![tests](https://github.com/bsidor2025-hub/dental-plan-handoff/actions/workflows/ci.yml/badge.svg)](https://github.com/bsidor2025-hub/dental-plan-handoff/actions/workflows/ci.yml)

After an exam, the dentist dictates the treatment plan. Today it is copied by hand three times before the patient signs, and nobody checks the copies against each other. Wrong tooth numbers turn up on treatment day, and missing insurance X-rays turn up after the patient has left.

This prototype captures the dentist's own words **once**, by speech recognition, so nobody retypes them. AI drafts the plan, and every line shows the exact words it came from. Fixed rules check for the X-rays the insurer needs. It follows the practice's own workflow: the hygienist goes over the draft with the dentist while the plan is presented to the patient, then **marks it reviewed on the dentist's verbal authorization**, naming the dentist. That sends it to the front desk without being retyped. Every change to the draft is recorded with who made it, when, and the value before and after. The AI never suggests treatment.

> CEN 4010 Final Project, Bernardo Sidor. **Synthetic data only.** This is not a medical device and must not be used with real patient data.

```mermaid
flowchart LR
    A[Dentist dictates] --> B[Speech recognition<br/>fills the dictation]
    B --> E2{Edited after<br/>capture?}
    E2 -- yes --> N[Note: dentist compares<br/>heard vs. submitted]
    E2 -- no --> C
    N --> C[AI drafts plan lines<br/>each cites its words]
    C --> D{K2 check:<br/>tooth and procedure<br/>in the cited words?}
    D -- no --> F[Flagged for dentist]
    D -- yes --> E[Draft]
    F --> R[Hygienist reviews<br/>with the dentist]
    E --> R
    X[X-ray rules + X-rays on file] --> R
    R -- "marked reviewed<br/>(dentist named)" --> L[Locked plan]
    L --> Q[Coordinator queue]
```

## What it demonstrates

| Path | What you see |
|---|---|
| Speech capture | **Dictate** fills the text from the dentist's voice. The review screen says whether it was captured by speech unedited, edited afterwards (changed words highlighted, review blocked until the change is checked with the dentist), or typed |
| Normal | Dictation → draft with highlighted source words → hygienist goes over it with the dentist → **Mark reviewed**, choosing the dentist who approved it → plan appears in the front-desk queue, field for field |
| Change history | Each plan lists every change: the AI's draft lines, edits, approvals, X-ray actions, the review and prices, with who, when, before and after. Append-only |
| S1 no treatment | Empty plan is marked reviewed and stays in the patient file; nothing is sent |
| S2 missing X-ray | "Crown on tooth 14" for a patient without a recent periapical X-ray → alert; review is blocked until the X-ray is taken or deferred with a reason |
| S3 correction | "Tooth 2, no, 3" → flagged, tooth left blank, never guessed |
| Authority | The hygienist must name the authorizing dentist; a coordinator or insurance user trying to mark a plan reviewed is refused, and the refusal is logged |
| Lock | A reviewed plan can't be edited; a correction creates version 2. A dentist's correction goes straight to the front desk; a hygienist's must be reviewed again |
| Failures | Queue down → 3 attempts → *Delivery failed* → coordinator retries. Rules or X-ray inventory down → "check not done", never a silent pass. AI error → plan note blocks the review |

## Quick start

Requires Python 3.11+ (tested on 3.12 and 3.14).

```bash
git clone https://github.com/bsidor2025-hub/dental-plan-handoff.git
cd dental-plan-handoff
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000 and sign in as a demo user. No API key is needed: without one the app uses the offline extractor.

**To use Claude for extraction**, set `ANTHROPIC_API_KEY` in the same terminal before starting: `$env:ANTHROPIC_API_KEY = "..."` in PowerShell, `export ANTHROPIC_API_KEY=...` on macOS/Linux. The app does not read a `.env` file; the other settings are listed in `.env.example`. Use synthetic dictations only.

| Setting | Default | Meaning |
|---|---|---|
| `DPH_EXTRACTOR` | `auto` | `auto` uses Claude if a key is set, else offline. `offline` or `claude` force one |
| `DPH_CLAUDE_MODEL` | `claude-opus-5-5` | Model for the Claude extractor |
| `DPH_DB` | `data/app.db` | SQLite file; delete it to start fresh |

## Demo walkthrough (about 5 minutes)

1. Sign in as **Ana (hygienist)**. *New dictation*, patient **P001**. Press **Dictate** (Edge or Chrome, allow the microphone) and say:
   *"Tooth 2, no, 3 needs a crown. Filling on fourteen, two surfaces. Crown on tooth 30."* Press **Stop**. (Or paste the text; it will be marked as typed.)
2. The plan opens in *Needs review* with a green "captured by speech, not edited" badge: line 1 is flagged, lines 1 and 3 need a periapical X-ray. Each line's words are highlighted in the dictation.
3. Going over it with the dentist, Ana edits line 1 to tooth 3, clicks **X-ray taken** on line 3, and defers line 1's X-ray with the dentist's reason.
4. Under *Reviewed with* she picks **Dr. Patel** and clicks **Mark reviewed and send to front desk**. The *Change history* at the bottom shows each step with before and after values.
5. Sign in as **Sam (coordinator)**: the plan is in the queue, marked reviewed by Ana and authorized by Dr. Patel, with teeth locked. Add prices.
6. Sign in as **Dr. Patel**, open the plan, *Correct this plan*: change a tooth. Version 2 goes straight to the front desk because the dentist made the change.
7. *Demo switches* → coordinator queue unreachable → mark another plan reviewed → *Delivery failed* → retry.
8. Try the edit case: dictate again, change one tooth number in the box before submitting. The change is highlighted and blocks the review until it is checked with the dentist and the note is cleared.

## Tests and evaluation

```bash
python -m pytest            # 82 tests: status rules, roles, lock, change history, X-ray rules, extraction, screens
python -m eval.run_eval     # scores the extractor on 24 synthetic dictations with answer keys
```

Results on the 38 expected lines (`eval/results/`):

| Extractor | Correct | Flagged (safe) | Missed | **Wrong, not flagged** | Median time |
|---|---|---|---|---|---|
| Offline | 36 | 2 | 0 | **1 (D17)** | under 0.01 s |
| Claude (`claude-opus-5-5`) | 36 | 1 | 1 (D19) | **0** | 2.0 s |

Cases D21–D24 are written the way speech recognition outputs text (no punctuation, "to" heard for "two"). The test set was written in the same project, so these numbers are optimistic. Run the Claude evaluation with `--extractor claude` when a key is set.

## Architecture

FastAPI + SQLite + server-rendered HTML. Components C1–C8 and controls K1–K6 come from my Assignment 2 design. Details, the status diagram and the role table: [`docs/architecture.md`](docs/architecture.md).

```
app/
  plans.py          C5 plan record: status rules, roles, review, lock, versions, change history (K3-K6)
  extraction/       C3: claude.py (only module that calls the AI, K1), offline.py, base.py (K2 check)
  xray_rules.py     C4 rule check            config/xray_rules.json   rules owned by the insurance specialist
  adapter.py        C7 mock practice software (X-ray inventory, coordinator queue)
  db.py             C2 source store, C8 append-only audit log
  main.py           screens                  templates/   C6 review screen and others
data/synthetic/     synthetic patients and X-rays
eval/               24 dictations with answer keys, scoring script, results
tests/              unit, scenario and screen tests
docs/               architecture, traceability, design changes, AI-use log
```

## Known limitations

- **One unsafe extraction error in the offline extractor** (D17: "Filling on 3, and 14 needs a crown" also gives *filling on 14*, unflagged). The quote on the review screen shows it, but nothing flags it. Claude gets this case right.
- **Demo sign-in, no passwords.** Real use needs the practice's identity provider.
- **Speech recognition is the browser's** (Microsoft's service in Edge, Google's in Chrome). The audio leaves the machine and is outside any BAA, so it is for invented dictations only. Its accuracy on real dental dictation, accents and exam-room noise has not been measured. Firefox has no speech recognition; there the dictation must be typed.
- **The practice software is a mock.** The real system and its interface are still unknown.
- **The X-ray rules are examples.** The insurance specialist has not reviewed them.
- **Not validated with practice staff.** Only one interview so far (a hygienist). The coordinator and insurance specialist have not been interviewed. The 60-second review target is not measured. The verbal authorization is recorded as the hygienist states it; the app can't verify that the dentist actually gave it.
- **No BAA**, so no real patient data can be sent to the AI. One machine, no encryption at rest, no availability measures.

More detail: [`docs/traceability.md`](docs/traceability.md) (every requirement's status) and [`docs/design-changes.md`](docs/design-changes.md).

## Data guidance

Use only the synthetic patients in `data/synthetic/seed.json` and invented dictations. Never paste real patient information into the app, an issue, or a prompt.

## AI assistance

Built with Claude Code as a development assistant. I reviewed and ran each change. What the AI drafted and what I changed or rejected is in [`docs/ai-use-log.md`](docs/ai-use-log.md).

## License

MIT. See [LICENSE](LICENSE). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md).
