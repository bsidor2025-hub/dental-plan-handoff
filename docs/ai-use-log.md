# AI-use log

Development assistant: Claude (Claude Code). The Assignment 1 and 2 logs are in those reports.
"My decision" is what I accepted, changed or rejected.

| Date | What the AI did | My decision |
|---|---|---|
| 2026-11-15 | Drafted the Checkpoint 1 report from my A2 report | Rejected the first 9-page draft as too long; accepted the shortened one after edits |
| 2026-12-06 | Proposed the day's build plan (controls first, AI last) from my A2 build order | Accepted; I chose Claude + offline fallback, HTML screens, local run + recording |
| 2026-12-06 | Wrote the plan record, status rules, roles, lock, audit (C5, C8) | Accepted. Later changed by me: the review workflow (see the last rows) |
| 2026-12-06 | Drafted the authority, lock and status tests. **Change from my checkpoint plan**: I had said I would write these myself; to finish today the AI drafted them | Accepted; they pass in CI. The authority tests were rewritten when I changed the review workflow |
| 2026-12-06 | Wrote the X-ray rule check and a synthetic rules file (C4) | Accepted as examples only. The practice's insurance specialist has not reviewed them; the report says so |
| 2026-12-06 | Wrote the offline extractor, the Claude extractor and the K2 check (C3) | Accepted. At first the Claude extractor was only tested with a fake client; I ran it with my own API key later (last row) |
| 2026-12-06 | Drafted the 20 synthetic dictations and answer keys | Accepted after I reviewed every answer key |
| 2026-12-06 | Built the screens; found and fixed three defects from the first screen check (unknown tooth showed X-ray "missing", initial status logged wrong, quote missed the word "tooth") | Accepted |
| 2026-12-06 | Declined to tune the offline extractor to pass eval case D17, because that would fit the test set; reported it as a limitation instead | Agreed. D17 is reported in the PDF as the one unsafe result |
| 2026-12-06 | I pointed out that typed capture misses the point of the project (hygienist mistyping). The AI added the Dictate button, raw-transcript storage, the speech/edited/typed marking, and the blocking note with highlighted changes | Accepted. I asked for this because the Dictate button is the core of the project |
| 2026-12-06 | Added 4 speech-style evaluation cases (D21–D24), answer keys written before running | Accepted after I reviewed the answer keys |
| 2026-12-06 | I pointed out that the app made the dentist click Confirm, but in the practice the dentist approves verbally and the hygienist marks the plan reviewed. I asked for that workflow, for dentist corrections to still be possible, and for a change log of the draft. The AI changed the permissions, added the authorizing-dentist choice, made dentist corrections go straight to the front desk, and added the per-plan change history | Accepted. This is the practice's current workflow, which I wanted automated, not changed |
| 2026-12-06 | I reported that the 2-minute screen lock locked the screen while the dentist was dictating. The AI removed the lock and its tests and recorded it as a design change | Accepted; I asked for it to be removed |
| 2026-12-06 | I ran the Claude evaluation with my own API key (key set in my terminal only, never in the repo). The AI added the results to the README, traceability and report | Accepted. Claude: 36/38 correct, 0 unsafe, median 2.0 s; it fixed D17 but missed one bridge line (D19, flagged) |
| 2026-12-06 | Drafted the Solution Design Report and its figures | Changed by me: removed the development history (changes from A2, how I used AI) because the report should describe the solution; asked for the accuracy as percentages; cut it from 11 to 7 pages for readability; deleted the opening summary and moved the review screen to Section 7 |
| 2026-12-06 | Corrected and reordered my Section 7 text | I wrote Section 7. The AI fixed one factual error (v2 is created only after the plan is locked, not for edits during the review), corrected wording and typos, and added the X-ray, change-history and dentist-correction sentences, which I kept |

**What I checked myself:** I read the whole report PDF and directed every change listed above. I reviewed all 24 evaluation answer keys. The review workflow in the app is the one I described from how the practice works today. I did not read the code line by line; I rely on the 82 passing tests and the screen checks shown in the report.
