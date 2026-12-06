# Contributing

This is a course prototype, but it is set up so another developer can pick it up.

1. **Synthetic data only.** Never commit or paste real patient data, keys, or credentials. Use `data/synthetic/` and `eval/dictations.json`.
2. **Branch, test, review.** Work on a branch. Run `python -m pytest` before opening a pull request. CI runs the same tests and the extraction evaluation.
3. **Controls are not optional.** A change must not weaken K1–K6 (see `docs/architecture.md`). The tests in `tests/test_authority.py` and `tests/test_lock_and_audit.py` are the contract for the dentist's authority and the lock.
4. **Rules and prompts are versioned.** Changing `config/xray_rules.json` means bumping its `version` and getting the insurance specialist's approval. Changing the extractor or its prompt means bumping its version and re-running `python -m eval.run_eval` (NFR-10).
5. **AI-assisted changes** are welcome but reviewed like any other change, and logged in `docs/ai-use-log.md`.
