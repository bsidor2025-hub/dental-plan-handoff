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
    D([Dentist]) -->|confirm, K3| C6
    C5 -->|confirmed plan only| C7[C7 Practice adapter<br/>mock]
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
| C8 Audit log | `app/db.py` `audit` | Append-only (triggers refuse update and delete); records rule and model versions. |

## Controls

| Control | Where | Test |
|---|---|---|
| K1 Only C3 calls the cloud AI | `app/extraction/claude.py` | `tests/test_boundaries.py` |
| K2 Each line cites its words; the tooth and procedure must be in them | `app/extraction/base.py` `verify` | `tests/test_extraction.py` |
| K3 Only a dentist confirms, never with anything open | `PlanService.confirm` | `tests/test_authority.py` |
| K4 Lock on confirmation; corrections create a new version | `PlanService.reopen` | `tests/test_lock_and_audit.py` |
| K5 Role permissions and 2-minute screen lock | `PERMISSIONS`, `main.current_user` | `tests/test_authority.py`, `tests/test_web.py` |
| K6 Append-only audit with versions | `audit` table triggers | `tests/test_lock_and_audit.py` |

## Plan status

```mermaid
stateDiagram-v2
    [*] --> Draft: extraction, nothing flagged
    [*] --> NeedsAttention: any line flagged
    NeedsAttention --> Draft: dentist resolves all flags
    Draft --> NeedsAttention: dentist marks a line wrong / hygienist edits
    Draft --> Confirmed: dentist confirms (no flags, X-ray alerts resolved or deferred)
    Confirmed --> Delivered: coordinator queue accepts
    Confirmed --> DeliveryFailed: 3 failed attempts
    DeliveryFailed --> Delivered: coordinator retries
    Confirmed --> [*]: no treatment (kept in file)
    Delivered --> NeedsAttention: reopen = new version
    Confirmed --> NeedsAttention: reopen = new version
    NeedsAttention: Needs dentist attention
    DeliveryFailed: Delivery failed
```

There is no automatic or timeout confirmation, and no path to Delivered skips Confirmed.

## Roles

| Action | Dentist | Hygienist | Coordinator | Insurance |
|---|:-:|:-:|:-:|:-:|
| Submit dictation | ✓ | ✓ | | |
| Edit or add a line (hygienist's change needs dentist approval) | ✓ | ✓ | | |
| Approve, remove, mark wrong, defer X-ray | ✓ | | | |
| Record a missing X-ray as taken | ✓ | ✓ | | |
| **Confirm and lock** | ✓ | | | |
| Reopen a confirmed plan (new version) | ✓ | ✓ | | |
| Add prices to a confirmed plan | | | ✓ | |
| Retry a failed delivery | | | ✓ | |
| View X-ray follow-ups and audit log | ✓ | ✓ | ✓ | ✓ |
