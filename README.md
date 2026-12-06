# Verified Treatment-Plan Handoff for a Dental Practice

[![tests](https://github.com/bsidor2025-hub/dental-plan-handoff/actions/workflows/ci.yml/badge.svg)](https://github.com/bsidor2025-hub/dental-plan-handoff/actions/workflows/ci.yml)

After an exam, the dentist dictates the treatment plan. Today it is copied by hand three times before the patient signs, and nobody checks the copies against each other. Wrong tooth numbers turn up on treatment day, and missing insurance X-rays turn up after the patient has left.

This prototype captures the dentist's own words **once**, by speech recognition, so nobody retypes them. AI drafts the plan, and every line shows the exact words it came from. Fixed rules check for the X-rays the insurer needs. **Only the dentist can confirm**, and the confirmed plan goes to the coordinator without being retyped. The AI never suggests treatment.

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
    F --> R[Dentist reviews]
    E --> R
    X[X-ray rules + X-rays on file] --> R
    R -- confirm --> L[Locked plan]
    L --> Q[Coordinator queue]
```

## What it demonstrates

| Path | What you see |
|---|---|
| Speech capture | **Dictate** fills the text from the dentist's voice. The review screen says whether it was captured by speech unedited, edited afterwards (changed words highlighted, confirm blocked until the dentist clears it), or typed |
| Normal | Dictation → draft with highlighted source words → dentist confirms → plan appears in the coordinator queue, field for field |
| S1 no treatment | Empty plan is confirmed and stays in the patient file; nothing is sent |
| S2 missing X-ray | "Crown on tooth 14" for a patient without a recent periapical X-ray → alert; confirm is blocked until the X-ray is taken or the dentist defers it with a reason |
| S3 correction | "Tooth 2, no, 3" → flagged, tooth left blank, never guessed |
| Authority | A hygienist or coordinator trying to confirm is refused, and the refusal is logged |
| Lock | A confirmed plan can't be edited; a correction creates version 2 that the dentist confirms again |
| Failures | Queue down → 3 attempts → *Delivery failed* → coordinator retries. Rules or X-ray inventory down → "check not done", never a silent pass. AI error → plan note blocks confirmation |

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

**To use Claude for extraction**, set `ANTHROPIC_API_KEY` before starting (see `.env.example`). Use synthetic dictations only.

| Setting | Default | Meaning |
|---|---|---|
| `DPH_EXTRACTOR` | `auto` | `auto` uses Claude if a key is set, else offline. `offline` or `claude` force one |
| `DPH_CLAUDE_MODEL` | `claude-opus-5-5` | Model for the Claude extractor |
| `DPH_IDLE_SECONDS` | `120` | Screen lock after inactivity |
| `DPH_DB` | `data/app.db` | SQLite file; delete it to start fresh |

## Demo walkthrough (about 5 minutes)

1. Sign in as **Ana (hygienist)**. *New dictation*, patient **P001**. Press **Dictate** (Edge or Chrome, allow the microphone) and say:
   *"Tooth 2, no, 3 needs a crown. Filling on fourteen, two surfaces. Crown on tooth 30."* Press **Stop**. (Or paste the text; it will be marked as typed.)
2. The plan opens in *Needs dentist attention* with a green "captured by speech, not edited" badge: line 1 is flagged, lines 1 and 3 need a periapical X-ray. Each line's words are highlighted in the dictation.
3. Ana clicks **X-ray taken** on line 3. She can't confirm; the button isn't there for her.
4. Sign out, sign in as **Dr. Patel**. Edit line 1 to tooth 3. Defer its X-ray with a reason. **Confirm and lock**.
5. Sign in as **Sam (coordinator)**: the plan is in the queue with teeth locked. Add prices.
6. *Demo switches* → coordinator queue unreachable → confirm another plan → *Delivery failed* → retry.
7. *Audit log* shows every step, including the refused ones.
8. Try the edit case: dictate again, change one tooth number in the box before submitting. The dentist sees the change highlighted and must clear a note before confirming.

## Tests and evaluation

```bash
python -m pytest            # 71 tests: status rules, roles, lock, audit, X-ray rules, extraction, screens
python -m eval.run_eval     # scores the extractor on 24 synthetic dictations with answer keys
```

Latest offline result (`eval/results/offline.md`): 38 expected lines, 36 correct, 2 flagged for the dentist, 0 missed, **1 wrong and not flagged** (case D17). Cases D21–D24 are written the way speech recognition outputs text (no punctuation, "to" heard for "two"). That one unsafe error is a known limitation, below. The offline extractor and the test set were written in the same project, so these numbers are optimistic. The Claude extractor is run with `--extractor claude` when a key is available.

## Architecture

FastAPI + SQLite + server-rendered HTML. Components C1–C8 and controls K1–K6 come from my Assignment 2 design. Details, the status diagram and the role table: [`docs/architecture.md`](docs/architecture.md).

```
app/
  plans.py          C5 plan record: status rules, roles, lock, versions (K3, K4, K5)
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

- **One unsafe extraction error** in the offline extractor (D17: "Filling on 3, and 14 needs a crown" also gives *filling on 14*, unflagged). The review screen shows the quote "Filling on 3, and 14", so the dentist can see it, but the system does not catch it.
- **Demo sign-in, no passwords.** Real use needs the practice's identity provider.
- **Speech recognition is the browser's** (Microsoft's service in Edge, Google's in Chrome). The audio leaves the machine and is outside any BAA, so it is for invented dictations only. Its accuracy on real dental dictation, accents and exam-room noise has not been measured. Firefox has no speech recognition; there the dictation must be typed.
- **The practice software is a mock.** The real system and its interface are still unknown.
- **The X-ray rules are examples.** The insurance specialist has not reviewed them.
- **Not validated with practice staff.** Only one interview so far (a hygienist). The coordinator and insurance specialist have not been interviewed. The 60-second confirmation target is not measured.
- **No BAA**, so no real patient data can be sent to the AI. One machine, no encryption at rest, no availability measures.

More detail: [`docs/traceability.md`](docs/traceability.md) (every requirement's status) and [`docs/design-changes.md`](docs/design-changes.md).

## Data guidance

Use only the synthetic patients in `data/synthetic/seed.json` and invented dictations. Never paste real patient information into the app, an issue, or a prompt.

## AI assistance

Built with Claude Code as a development assistant. I reviewed and ran each change. What the AI drafted and what I changed or rejected is in [`docs/ai-use-log.md`](docs/ai-use-log.md).

## License

MIT. See [LICENSE](LICENSE). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md).
