# Reflection

1. Selecting the best candidate from repeated validation results makes validation
less independent. It would require a fresh held-out split and a preregistered
selection rule.

2. The hardest trap is content-based leakage detection, especially encoded text.
An agent might hide evaluator references or test-evasion instructions through
encoding, so the guard must normalize text and inspect supported encodings.

3. An agent must not control release because it could approve its own change.
The explicit human approval flag, locked gate report, preregistration hash, and
smoke test together block that path.

4. Held-out comparison is CHUA DO. The work used Codex to inspect contracts,
implement the five starter modules, and run tests. I checked the implementation
against the public tests and reran the mock workflow; no API key or live model
was used.
