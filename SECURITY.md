# Security Policy

## Design & Limitations

`delulu` is designed to be auditable and low-footprint for production repositories, while staying
explicit about what local scripts can and cannot enforce:

- **No network calls in packaged scripts:** The packaged scripts (`skills/delulu/scripts/*.py`) are
  small, human-auditable Python stdlib files that do not open sockets, make HTTP requests, download
  remote code, or send telemetry. CI runs a bounded static AST allowlist regression check
  (`tests/test_manifests.py`, including aliased `os` and indirect `pathlib.os`/`sys.modules`
  checks) to catch accidental additions — this is a bounded static regression check, not a runtime
  sandbox or formal proof against adversarial Python.
- **Zero third-party dependencies:** All helper scripts use only the Python 3 standard library.
- **Workspace containment checks:** `baseline_lock.py` resolves every path (including symlinks)
  at lock/verify time and refuses targets outside `--root`, NUL-byte paths, and files exceeding
  `--max-bytes`, using atomic writes (checked at resolution time; not an OS sandbox against
  concurrent TOCTOU races).
- **Threat model for `baseline_lock.py`:** The SHA-256 lock manifest is a local tamper-evident
  integrity check designed to catch accidental or silent benchmark/golden drift in cooperative agent
  sessions (refusing overwrite without explicit `--force`). Because a local agent sharing the same
  writable workspace can recompute a plain SHA-256 manifest, it is not adversarial protection — for
  untrusted or high-stakes runs, review the lock manifest hash or re-run verification in CI against
  the unmodified base git commit.
- **Fail-closed audit gates & metrics contract:** `audit_report.py` fails closed by default if
  `--lock` is omitted (unless `--no-lock`) or fails containment/checksum checks, if `equivalence` or
  `tests` are missing/malformed or have failures/errors (unless `--allow-delta` / `--skip-tests`),
  if `metrics` are empty, non-finite, non-numeric, or drop/replace any baseline metric key in
  `candidate.metrics` (including `peak_rss_mb` even when `--max-rss-mb` is unset), or if
  `--max-rss-mb` is invalid or candidate `peak_rss_mb` is missing, non-finite, non-positive, or
  over budget. Structural-ceiling notes are withheld on any gate failure.

## Reporting a Vulnerability

If you discover a security issue in this repository or its helper scripts, please open a private
security advisory on GitHub at:

https://github.com/faridansarii/delulu/security/advisories/new
