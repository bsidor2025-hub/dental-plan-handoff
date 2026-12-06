# Security and privacy

- The prototype is **not** for real patient data. It has no real sign-in, no encryption at rest, and runs on one machine.
- Real use would need: the practice's identity provider, encrypted storage, HTTPS, and a signed Business Associate Agreement (BAA) with the AI provider that excludes training on the data (NFR-01).
- Only `app/extraction/claude.py` calls the cloud AI; a test enforces this (`tests/test_boundaries.py`).
- If you find a problem, open an issue without including any real data.
