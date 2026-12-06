# Changes from the Assignment 2 design

Changes made while building, with the reason and the effect.

| # | Planned (A2) | Built | Why | Effect |
|---|---|---|---|---|
| 1 | C3 returns `excerpt_start`/`excerpt_end` character positions | The model returns the **quoted words**; the code finds them in the transcript | Character counting is unreliable in language-model output. A quote can be checked exactly; a wrong position can't. | K2 is stronger: a quote that isn't in the dictation is caught and the line is flagged. |
| 2 | Failed extraction → affected items flagged | Failed extraction → **plan note** that blocks confirmation until the dentist clears it | With no items there is nothing to flag, so an empty plan would look like "no treatment" and a failed AI call could pass as a valid plan. Caught while writing the confirm rule, before any test ran. | An AI outage can't produce a confirmable empty plan (`test_failed_extraction_needs_dentist_and_cannot_confirm_empty`). |
| 3 | No transition out of Delivery failed | Coordinator can **retry** | Without it, a plan stuck after a network blip needed a new version and a dentist re-confirmation for no clinical reason. | Retry doesn't change clinical content, so the lock still holds. |
| 4 | Not specified | **Unknown tooth → X-ray "check not done"** | A per-tooth rule can't be checked without the tooth. Showing "missing" was misleading. | Found by looking at the review screen during the first demo run. |
| 5 | Hygienist corrects items | Hygienist edits are **flagged for dentist approval**; only the dentist removes lines | Keeps the dentist's authority over the plan's content, not only over the final click. | |
| 6 | Audio capture (step 5) | **Not built** | Time. The typed path exercises the same pipeline after capture. | FR-01 partial. |
