# Architecture

The design comes from my Assignment 2 Solution Design Report. The base is the **Document Intelligence** pipeline from the course guide: register a source, extract candidate items linked to it, have an authorized person review them, and produce one work product. Status and audit come from the **Case and Workflow** pattern.

## Components

```mermaid
flowchart LR
    H([Dentist speaks]) -->|speech recognition| C1[C1 Capture<br/>Dictate button]
    C1 --> C2[(C2 Source store<br/>unchanged)]
    C2 --> C3[C3 AI extraction<br/>Claude or offline]
    C3 -->|lines + quotes| K2{{K2 excerpt check}}
    K2 --> C5[(C5 Plan record<br/>status, version, lock)]
    C4[C4 X-ray rule check<br/>fixed rules] --> C5
    C5 <--> C6[C6 Review screen]
    D([Hygienist with dentist's<br/>verbal OK]) -->|mark reviewed, K3| C6
    C5 -->|reviewed plan only| C7[C7 Practice adapter<br/>mock]
    C7 --> Q([Coordinator queue])
    C7 -->|X-ray inventory| C4
    C3 -.->|K1 only caller| E1[(E1 Claude API)]
    C5 --> C8[(C8 Audit log<br/>append-only)]
```

| Component | Code | What it does |
|---|---|---|
| C1 Capture | `app/templates/dictation.html`, `/dictation` | **Dictate** button: browser speech recognition fills the dictation. Keeps the raw transcript; the server records speech, speech-then-edited, or typed. |
| C2 Source store | `app/db.py` `sources` | Keeps the dictation unchanged (a database trigger refuses updates). |
| C3 AI extraction | `app/extraction/` | Claude with a JSON schema, or the offline pattern extractor when there is no API key. |
| C4 X-ray rule check | `app/xray_rules.py`, `config/xray_rules.json` | Compares each line with the insurer's X-ray rules and the X-rays on file. |
| C5 Plan record | `app/plans.py` | Status rules, roles, lock, versions. Every action goes through here. |
| C6 Review screen | `app/templates/plan.html` | Each line beside the highlighted words it came from; flags and X-ray alerts stand out. |
| C7 Practice adapter | `app/adapter.py` | Mock of the practice software: X-ray inventory and coordinator queue. |
| C8 Audit log | `app/db.py` `audit` | Append-only (triggers refuse update and delete). Every change to a plan has who, when, the value before and after, and the rule and model versions. Shown per plan as *Change history*. |

## Controls

| Control | Where | Test |
|---|---|---|
| K1 Only C3 calls the cloud AI | `app/extraction/claude.py` | `tests/test_boundaries.py` |
| K2 Each line cites its words; the tooth and procedure must be in them | `app/extraction/base.py` `verify` | `tests/test_extraction.py` |
| K3 A plan is marked reviewed only by the dentist, or by the hygienist naming the dentist who authorized it; never with anything open | `PlanService.mark_reviewed` | `tests/test_authority.py` |
| K4 Lock when reviewed; corrections create a new version | `PlanService.reopen` | `tests/test_lock_and_audit.py` |
| K5 Role permissions and 2-minute screen lock | `PERMISSIONS`, `main.current_user` | `tests/test_authority.py`, `tests/test_web.py` |
| K6 Append-only audit and change history (who, when, before, after, versions) | `audit` table triggers, `PlanService._log` | `tests/test_lock_and_audit.py`, `tests/test_change_history.py` |

## Plan status

```mermaid
stateDiagram-v2
    [*] --> Draft: extraction, nothing flagged
    [*] --> NeedsReview: any line flagged or plan note
    NeedsReview --> Draft: all flags resolved
    Draft --> NeedsReview: a line marked wrong
    Draft --> Reviewed: marked reviewed, dentist named (no flags, X-ray alerts resolved or deferred)
    Reviewed --> Delivered: front-desk queue accepts
    Reviewed --> DeliveryFailed: 3 failed attempts
    DeliveryFailed --> Delivered: coordinator retries
    Reviewed --> [*]: no treatment (kept in file)
    Delivered --> NeedsReview: hygienist correction = new version
    Delivered --> Reviewed: dentist correction = new version, sent at once
    NeedsReview: Needs review
    DeliveryFailed: Delivery failed
```

There is no automatic or timeout review, and no path to Delivered skips Reviewed. A dentist's correction still stops in Needs review if it opens an X-ray alert.

## Roles

| Action | Dentist | Hygienist | Coordinator | Insurance |
|---|:-:|:-:|:-:|:-:|
| Submit dictation | ✓ | ✓ | | |
| Edit, add, approve, remove, mark wrong, defer X-ray, clear note | ✓ | ✓ | | |
| Record a missing X-ray as taken | ✓ | ✓ | | |
| **Mark reviewed** (locks it and sends it to the front desk) | ✓ (own authorization) | ✓ (must name the dentist who authorized it) | | |
| Correct a reviewed plan (new version) | ✓ (sent at once) | ✓ (reviewed again) | | |
| Add prices to a reviewed plan | | | ✓ | |
| Retry a failed delivery | | | ✓ | |
| View X-ray follow-ups and audit log | ✓ | ✓ | ✓ | ✓ |
