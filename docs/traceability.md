# Requirements traceability

Planned = Assignment 2 baseline. Status is what the prototype actually does today.

| Req | Requirement (short) | Status | Implementation | Evidence |
|---|---|---|---|---|
| FR-01 | Capture dictation (audio or typed) | Done: browser speech recognition, or typed; the server records which, and whether speech was edited | `dictation.html`, `PlanService.capture_method` | `test_capture.py`; button tested in the browser with a simulated recognizer, not a real microphone |
| FR-02 | Draft plan, each line linked to its words | Done | `extraction/`, `verify` | `test_extraction.py`, eval: 36/38 lines correct (offline and Claude) |
| FR-03 | Flag unclear items, don't guess | Done. Offline: **one unsafe miss (D17)**. Claude: none | offline patterns or Claude, then K2 | all 7 unclear cases flagged by both; `eval/results/` |
| FR-04 | X-ray rules check and alert | Done | `xray_rules.py` | `test_xray_rules.py` (S2 and its negative) |
| FR-05 | Only the dentist confirms → **changed** (design change 8): the dentist's verbal approval, recorded by the hygienist who names the dentist; or the dentist directly | Done | `PlanService.mark_reviewed` | `test_authority.py` |
| FR-06 | Reviewed plan to the front desk automatically; no-treatment stays in file | Done (mock queue) | `deliver`, `adapter.py` | `test_delivery.py` (field-by-field, S1) |
| FR-07 | Lock when reviewed; correction = new version | Done; a dentist's correction is sent at once | `reopen` | `test_lock_and_audit.py` |
| FR-08 | Attach required X-rays for pre-authorization | **Partial**: plan carries the X-ray status and deferral reason; no image attached | `payload` | `test_xray_rules.py` |
| NFR-01 | Patient data only in approved systems; BAA | **Partial**: AI boundary enforced in code; browser speech recognition sends audio to Microsoft/Google, outside any BAA; synthetic data only | `claude.py`, `dictation.html` | `test_boundaries.py` |
| NFR-02 | Logged-in staff only; 2-minute screen lock | **Changed**: signed-in staff only, at demo level (no passwords). The screen lock was removed: it locked the screen while the dentist was dictating, and the practice doesn't need it | `current_user` | `test_web.py` |
| NFR-03 | Role permissions; refusals logged | Done | `PERMISSIONS` | `test_authority.py` |
| NFR-04 | Line-to-words link; full history | Done: per-plan change history with who, when, before and after | K2, audit | `test_lock_and_audit.py`, `test_change_history.py` |
| NFR-05 | One status per plan | Done | `Status`, `_status_for` | `test_lock_and_audit.py` |
| NFR-06 | Practice numbering and names; review in ≤60 s | **Partial**: numbering and names done; 60 s not measured with a dentist | `vocab.py`, `plan.html` | — |
| NFR-07 | Draft ≤30 s; X-ray check ≤10 s | Done. Offline: under 0.01 s. Claude: median 2.0 s, max 5.1 s (24 dictations). X-ray check not timed separately | eval timing | `eval/results/offline.md`, `eval/results/claude.md` |
| NFR-08 | AI only records what was said | Done | K2 rejects lines without matching words | `test_claude_output_is_verified_by_k2` |
| NFR-09 | Only a person's action marks a plan reviewed, never a timeout | Done; a hygienist must name the authorizing dentist | | `test_no_automatic_or_timeout_review`, `test_hygienist_must_name_a_dentist` |
| NFR-10 | Rule/AI changes owned and re-tested | **Partial**: versions recorded on every plan and audit row; CI re-runs eval; no approval workflow | `xray_rules.json` version | CI workflow |
| NFR-11 | Synthetic test data only | Done | `data/synthetic/` | `test_boundaries.py` |
| NFR-12 | 99% availability; paper fallback | **Not built** (single machine). Delivery retry and Delivery failed are built | `deliver` | `test_delivery.py` |
