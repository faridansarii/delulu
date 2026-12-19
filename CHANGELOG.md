# Changelog

All notable changes to `delulu` are documented here.

## [1.0.0] - 2026-12-19

### Added
- Dual-mode `skills/delulu/SKILL.md`: `draft` (repo-grounded prompt architect) and `run` (5-stage
  SHA-checked execution harness with Amdahl's Law pre-check, cooperative threat-model scope, and
  structural-ceiling stop rule; invoked via `/delulu ...` where supported or natural language).
- Zero-dependency Python stdlib guard scripts (`skills/delulu/scripts/`):
  - `baseline_lock.py`: cooperative local SHA-256 baseline/golden drift checker with resolution-time
    workspace containment and symlink checks, NUL-byte rejection, file-size caps, manifest
    self-checksums, and hardened malformed-input handling (`schema_version` bool rejection, invalid
    UTF-8, deep JSON `RecursionError`, and `CORRUPT_ENTRY` checks).
  - `audit_report.py`: fail-closed verification of baseline lock, 0-diff equivalence, test
    pass/fail/error counts, full baseline-metric retention contract (finite numbers, preventing
    dropped or replaced regressed metrics), and finite positive `--max-rss-mb` caps; suppresses
    structural-ceiling notes and tags deltas `(unverified)` on failed runs; escapes Markdown and TSV
    cells; emits Markdown, Slack-ready TSV (with `Audit Gate` PASS/FAIL verdict and failures), or
    strict RFC-compliant JSON (`allow_nan=False`).
- Progressive-disclosure references (`skills/delulu/references/`):
  - `archetypes.md`: 6 grounded engineering archetypes with explicit repro-command and
    structural-ceiling reporting.
  - `anti-cheat-and-audit.md`: 8 agent failure/cheat patterns and a Stage 3 self-audit checklist.
  - `case-study.md`: reproducible walkthrough paired with the runnable zero-dependency synthetic
    demo in `examples/log-aggregator/` (`run_demo.py`, including disk-backed `--demo-tamper`
    verification).
- Multi-agent manifests for `skills.sh`, Antigravity (`plugin.json`), Claude Code
  (`.claude-plugin/`), Cursor (`.cursor-plugin/`), and OpenAI Codex (`.codex-plugin/` +
  `.agents/plugins/`).
- Automated CI matrix across Python 3.10–3.13 (`29` unit, manifest, demo, and bounded static AST
  allowlist regression tests).
