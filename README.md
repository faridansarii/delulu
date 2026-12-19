<div align="center">

<h1>delulu</h1>

**Delusional prompting that doesn't ship slop.**<br>
A SHA-checked engineering harness for **10x–100x** search targets, root-cause bug hunts, and safe codebase deletion — with cooperative SHA-256 baseline drift checks, 0-diff invariants, Amdahl's Law pre-checks, and fail-closed audit gates.

[![GitHub stars](https://img.shields.io/github/stars/faridansarii/delulu?style=flat-square&color=bf4520)](https://github.com/faridansarii/delulu/stargazers)
[![skills.sh installs](https://skills.sh/b/faridansarii/delulu?style=flat-square)](https://skills.sh/faridansarii/delulu/delulu)
[![CI](https://img.shields.io/github/actions/workflow/status/faridansarii/delulu/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/faridansarii/delulu/actions/workflows/ci.yml)
[![Helper Scripts: Offline Stdlib](https://img.shields.io/badge/helper_scripts-offline_stdlib-2d3142?style=flat-square)](PRIVACY.md)
[![MIT license](https://img.shields.io/badge/license-MIT-555555?style=flat-square)](LICENSE)

<code>npx skills add faridansarii/delulu</code>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/hero/harness-dark.svg">
  <img src="docs/hero/harness-light.svg" alt="Delulu 5-Stage SHA-Checked Engineering Harness" width="900">
</picture>

</div>

---

## Why Naive "Make This 100x Faster" Prompts Fail

Asking an AI coding agent for *"a small optimization"* gets you a timid 15% tweak. Asking blindly for *"make this 100x faster"* gets you broken edge cases, silently weakened tests, memory leaks, or a gamed benchmark.

**The point of delusional prompting is the search pressure, not the literal number** — and it only works when wrapped in an explicit, SHA-checked verification harness.

| Failure Mode | Naive "Be Delusional" Prompt | `delulu` Harness |
| --- | --- | --- |
| **Optimizing a 2% slice** | Blindly chases 100x on local CPU while 90% is an external API | **Stage 0 Amdahl Gate** profiles controllable vs. fixed external walls first |
| **Silent benchmark drift** | Agent tweaks the harness or drops slow cases mid-run | **`baseline_lock.py`** SHA-256 locks benchmark + golden output *before* edits (audit trail for cooperative agents; verify hashes in review/CI for untrusted runs) |
| **Silent output drift** | Gets fast by skipping edge cases, tie-breaks, or schema fields | **0-Diff Invariant** diffs every output field against a frozen base snapshot |
| **Prod OOM / races** | Ships unbounded caches, lifetime bugs, or zombie workers | **Stage 3 Adversarial Audit** actively tries to break concurrency, RSS, and shutdown |
| **Endless rabbit holes** | Keeps rewriting after hitting diminishing returns | **Stage 4 Structural Ceiling** identifies where the remaining wall is and stops cleanly |

---

## Reproducible Demo (Run It Yourself in 3 Seconds)

Clone this repo and run the self-contained, zero-dependency **synthetic** demo ([examples/log-aggregator/](examples/log-aggregator/)) on Python 3.10+. It deliberately stacks four classic bottlenecks (dominated by 7,055 per-row SQLite commits) to show the full SHA-checked harness end-to-end:

```bash
python3 examples/log-aggregator/run_demo.py
```

Typical range on an Apple M3 Max (Python 3.12, 8,000 synthetic JSONL events / 7,054 unique SQLite rows + 24 grouped p95 summaries): **`~1.8–2.9 s → ~23–29 ms` (`~70–100x` faster**; single-shot runs have reached `~122x`). Actual ratios vary significantly across machines and filesystems (e.g., macOS APFS vs. Linux ext4 vs. tmpfs) because the baseline is dominated by per-row SQLite commit latency:

| Metric | Before | After | Delta |
| --- | ---: | ---: | ---: |
| `wall_time_s` | `~1.8–2.9` | **`~0.023–0.029`** | **`~70–100x lower`** |
| `events_per_sec` | `~2,800–4,500` | **`~270,000–350,000`** | **`~70–100x higher`** |
| `sql_commits` | `7,055` | **`1`** | **`7,055x lower`** |

- **Baseline lock:** `PASS (2/2 files intact)` (`events.jsonl` and `golden.json` read back and verified from disk)
- **Equivalence:** `0 diffs across 7,080 item(s)` (`7,054` persisted SQLite rows + `24` summary groups + `2` aggregate totals checked for exact value parity)
- **Note on tests:** `run_demo.py` passes `--skip-tests` because it is a standalone timing/parity script rather than a pytest runner; run `pytest -v` for the full test suite.

Watch the anti-cheat gate catch a tampered workload live (truncates `events.jsonl` *before* the optimized run, triggering both lock and equivalence failures):

```bash
python3 examples/log-aggregator/run_demo.py --demo-tamper
# -> Delulu Audit Gate: FAIL (Baseline lock + Equivalence gate failures, exit code 1)
```

Full step-by-step breakdown in [skills/delulu/references/case-study.md](skills/delulu/references/case-study.md).

---

## Install

### Universal (Agent Skills standard via `npx skills add`)

```bash
npx skills add faridansarii/delulu
```

Compatible with Agent Skills clients supported by `npx skills add`. Native plugin manifests are included for **Antigravity** (`plugin.json`), **Claude Code** (`.claude-plugin/`), **Cursor** (`.cursor-plugin/`), and **OpenAI Codex** (`.codex-plugin/`, `.agents/plugins/`).

### Claude Code Plugin Marketplace

```text
/plugin marketplace add faridansarii/delulu
/plugin install delulu@delulu
```

---

## Two Modes

Invoke the `delulu` skill in **draft** or **run** mode (via `/delulu draft ...` / `/delulu run ...` in agents that expose skills as slash commands, or in plain English):

### 1. Draft Mode (`/delulu draft`) — Write a Repo-Grounded High-Leverage Prompt
Inspects your actual repository first (test/lint commands, container RAM/CPU limits, deployment boundaries, Amdahl bottleneck split) and outputs **both** a short blunt prompt and a 4-step structured harness prompt, checked against a 7-point quality gate.

```text
/delulu draft make our ingestion pipeline 10x-100x faster with 0 output diffs
/delulu draft delete half of src/billing without changing any public behavior
/delulu draft eliminate these intermittent duplicate webhook bugs permanently
```

### 2. Run Mode (`/delulu run`) — Execute the Full 5-Stage Loop
Cuts a branch, records SHA-256 hashes of the benchmark + golden snapshot outside `src/`, profiles before every wave, enforces 0 diffs and untouched tests, runs a structured self-audit, and prints a gated before/after + structural-ceiling report.

```text
/delulu run profile and optimize our checkout query path with a frozen 0-diff baseline
```

---

## 6 Built-In Engineering Archetypes

Loaded on demand via progressive disclosure (`skills/delulu/references/archetypes.md`) so your agent's context window stays lean (`SKILL.md` is `< 190` lines):

1. **Performance / Latency / Throughput (`10x–100x`)**
2. **Deep Bug Hunt & Invariant Proving** (root-cause + property tests)
3. **Radical Codebase Deletion / Simplification** (`40–50%` LOC cut, 100% API parity)
4. **Accuracy / ML & LLM Eval Quality** (strict held-out discipline, variance-aware)
5. **Reliability / Concurrency Hardening** (stress, fault injection, RSS/FD/PID audit)
6. **Architecture Refactor / Subsystem Migration** (shadow parity snapshot + safe rolling deploy)

---

## Zero-Dependency Guard Scripts

Unlike pure-prose prompt templates, `delulu` ships two small, auditable Python stdlib scripts (zero third-party packages, no network calls — regression-checked in CI with a bounded static stdlib import/attribute AST test; not a runtime sandbox):

```bash
# 1. Record SHA-256 hashes of your benchmark harness and golden output BEFORE editing src/
python3 skills/delulu/scripts/baseline_lock.py lock \
  --manifest /tmp/baseline.lock.json \
  /tmp/bench.py /tmp/golden.json

# 2. After iterating, check for drift + 0 diffs + tests + RSS budget and render the report
python3 skills/delulu/scripts/audit_report.py \
  --lock /tmp/baseline.lock.json \
  --baseline /tmp/baseline.json \
  --candidate /tmp/candidate.json \
  --max-rss-mb 1024 \
  --format markdown   # or --format tsv (includes PASS/FAIL verdict & failures for Slack)
```

`audit_report.py` **fails closed by default** and exits non-zero if `--lock` is omitted (unless `--no-lock`), if any locked file changed by even 1 byte or `manifest_sha256` was edited, if `equivalence` is missing/malformed or `diffs != 0` (unless `--allow-delta`), if `tests` is missing/malformed or has failures/errors or `passed < 1` (unless `--skip-tests`), if `metrics` violate the comparison contract, or if `--max-rss-mb` is non-finite/non-positive or candidate `peak_rss_mb` is missing, non-finite, non-positive, or over budget. Structural-ceiling notes are suppressed when any gate fails.

- **Metrics comparison contract:** Both `baseline.metrics` and `candidate.metrics` must be non-empty JSON objects mapping metric names to finite numbers (excluding booleans, `NaN`, and `±Infinity`). **Every key recorded in `baseline.metrics` must remain present as a finite number in `candidate.metrics`** — dropping a regressed metric (such as `peak_rss_mb`, even without `--max-rss-mb`) or replacing it with `"skipped"` fails the gate. Additional finite candidate-only metrics are allowed for display.

> **Threat model note:** `baseline_lock.py` uses local SHA-256 hashes to catch accidental or silent benchmark drift in cooperative agent runs. It is **not** adversarial protection — an agent with write access to the same workspace can recompute a local manifest, so verify the lock hash during code review or in CI against the base git commit for untrusted runs.

---

## Security & Privacy

- **No network calls · 0 telemetry · 0 third-party dependencies** in packaged scripts ([SECURITY.md](SECURITY.md), [PRIVACY.md](PRIVACY.md))
- Path-containment and symlink-escape checks at resolution time in `baseline_lock.py`
- Tested in CI across Python 3.10–3.13 (`pytest -v`)

---

## License

[MIT](LICENSE) © 2026 Farid Ansari
