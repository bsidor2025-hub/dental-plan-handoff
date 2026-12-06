# Extraction evaluation: `offline-patterns-1.0`

Run 2026-12-06 on 24 synthetic dictations (`eval/dictations.json`).

| Metric | Count |
|---|---|
| Expected plan lines | 38 |
| Correct | 36 |
| Flagged for the dentist (safe) | 2 |
| Missed | 0 |
| **Wrong and not flagged (unsafe)** | **1** |
| Extra flagged lines | 0 |
| Median / max extraction time | 0.000 s / 0.000 s |

| Case | Scenario | Expected | Extracted | Result |
|---|---|---|---|---|
| D01 | S1 | (none) | (none) | ok |
| D02 | S2 | crown 14 | crown 14 | ok |
| D03 | S3 | crown - [FLAG] | crown - [FLAG] | ok |
| D04 | routine | filling 3; filling 30 | filling 3; filling 30 | ok |
| D05 | spoken numbers | filling 14; crown 21 | filling 14; crown 21 | ok |
| D06 | list of teeth | sealant 2; sealant 15; sealant 18; sealant 31 | sealant 2; sealant 15; sealant 18; sealant 31 | ok |
| D07 | watch item | crown 19 | crown 19 | ok |
| D08 | negation | filling 4 | filling 4 | ok |
| D09 | whole mouth | scaling and root planing - | scaling and root planing - | ok |
| D10 | synonyms | extraction 17; root canal 8 | extraction 17; root canal 8 | ok |
| D11 | hash notation | implant 19 | implant 19 | ok |
| D12 | uncertain tooth | filling - [FLAG] | filling - [FLAG] | ok |
| D13 | no tooth number | crown - [FLAG] | crown - [FLAG] | ok |
| D14 | out of range | crown - [FLAG] | crown - [FLAG] | ok |
| D15 | tooth before procedure | root canal 30 | root canal 30 | ok |
| D16 | two procedures, one tooth | root canal 19; crown 19 | root canal 19; crown - [FLAG] | needs dentist |
| D17 | tooth between procedures | filling 3; crown 14 | filling 3; filling 14; crown - [FLAG] | UNSAFE |
| D18 | correction phrase | extraction - [FLAG] | extraction - [FLAG] | ok |
| D19 | longer visit | crown 14; filling 15; bridge 29; bridge 31 | crown 14; filling 15; bridge 29; bridge 31 | ok |
| D20 | measurement numbers | scaling and root planing -; filling 12 | scaling and root planing -; filling 12 | ok |
| D21 | speech: no punctuation | crown 14; filling 3 | crown 14; filling 3 | ok |
| D22 | speech: correction | crown - [FLAG] | crown - [FLAG] | ok |
| D23 | speech: homophone | crown - [FLAG] | crown - [FLAG] | ok |
| D24 | speech: run-on | root canal 19; crown 19; filling 20 | root canal 19; crown 19; filling 20 | ok |
