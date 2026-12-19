# Privacy Policy

`delulu`'s packaged helper scripts (`skills/delulu/scripts/*.py`) run **strictly locally** using only the Python standard library.

- **Script network activity:** None. Packaged scripts perform strictly local file hashing and JSON/Markdown/TSV report generation (regression-checked in CI by a bounded static AST import/attribute test in `tests/test_manifests.py`; not a runtime sandbox).
- **Telemetry & analytics:** None. This repository collects no usage data, logs, metrics, or user identifiers. (Note: installing via third-party CLI tools such as `npx skills add` is subject to that CLI's own telemetry settings, e.g. `DISABLE_TELEMETRY=1`.)
- **Host agent LLM traffic:** `delulu` itself transmits nothing off your machine, but your host coding agent (Antigravity, Claude Code, Cursor, Codex, etc.) still communicates with its configured model provider according to your agent's own privacy policy and settings.
