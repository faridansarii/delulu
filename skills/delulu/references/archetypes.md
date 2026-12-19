# Task Archetypes & Grounded Templates

Load this reference during Stage 0 / Draft Mode. Replace every `<PLACEHOLDER>` with concrete file
paths, commands, workload paths, and operational constraints discovered during Repo Recon. Only
Archetype 1 includes a pre-written **Raw Blunt Mode** block below; for Archetypes 2–6, synthesize a
10–15 line Raw Blunt variant from the Structured Loop template (preserving goal, branch safety,
frozen baseline lock via `baseline_lock.py`, hard invariants, and proof/ceiling requirements).

---

## 1. Performance / Latency / Throughput (10x–100x)

### Raw Blunt Mode
```text
Make <PIPELINE_OR_ENDPOINT> 10x–100x faster on <FIXED_REAL_WORKLOAD>.

Do not scope this like a cautious incremental PR. You have permission to question the whole design —
algorithms, data structures, concurrency model, batching, pipelining, caching, serialization, DB
round-trips, or library internals — whatever actually moves the needle. Work on a new git branch;
never touch main.

Hard invariants:
- 0-diff output equivalence on <FIXED_REAL_WORKLOAD>: <EXACT_FIELDS> must match main identically.
- <LINT_CMD>, <TYPECHECK_CMD>, and <TEST_CMD> must pass with zero loosened assertions.
- Production limits must hold: <RAM_CAP>, <HEALTH_LATENCY_CAP>, <DURABILITY_AND_BOUNDARY_RULES>.
- Same models and input quality (zero quality shortcuts).

Build and SHA-lock a standalone benchmark + golden diff script outside src/ first, record the
uncontended baseline on main, profile where wall time actually goes, iterate in measured waves until
you hit a real structural wall, run an adversarial audit on your changes, and report the exact repro
command, raw before/after numbers, 0-diff proof, and remaining structural ceiling.
```

### Structured Loop Mode
```text
Goal:
Make <SUBSYSTEM> <METRIC> 10x–100x faster on <REAL_WORKLOAD>.

Mindset:
- Treat 10x as the floor and 100x as the search target so you question the architecture (such as
  <BOTTLENECKS_FOUND_IN_RECON>) instead of stopping at a 15–30% local tweak.
- Work on a new git branch. Never touch `main`.

Step 1 — Lock the frozen baseline & golden snapshot BEFORE editing product code:
1. Write a standalone benchmark + equivalence script outside `src/` that records `main`'s
   uncontended baseline on <REAL_WORKLOAD>:
   - Wall-clock time by phase (<PHASE_1>, <PHASE_2>, <PHASE_3>), SQL/API counts, peak RSS, and
     health-check p99 under load.
   - Exact golden output snapshot of <EXACT_OUTPUT_FIELDS>.
2. Lock the harness and golden snapshot with `baseline_lock.py` so any mid-run baseline edit is
   detected at verification time.

Step 2 — Profile & attack the biggest bottlenecks:
- Profile with real tools (`cProfile` / `py-spy` / phase timers / SQL event listeners) before every
  wave. Respect Amdahl's Law; revert anything that adds complexity without measured uncontended gain.

Step 3 — Non-negotiable invariants (must hold on every wave):
- Zero output drift: 0 diffs against the frozen golden snapshot.
- Operational safety: within <RAM_CPU_LIMITS>, flat RSS across sustained stress runs, zero zombie
  processes/threads after shutdown, crash recovery intact.
- Full verification passes untouched: `<LINT_CMD>`, `<TYPECHECK_CMD>`, `<FULL_TEST_CMD>`.

Step 4 — Adversarial self-audit & proof report:
- Actively try to break your changes: concurrency races, stale caches, C-buffer/lifetime hazards,
  monkeypatch/test-seam compatibility, connection pool exhaustion, worst-case input sizes.
- Report:
  1. Exact unmodified repro command.
  2. Raw before vs. after table by phase + peak RSS + query/call counts.
  3. Proof of 0 diffs + untouched baseline lock + full test pass.
  4. Structural ceiling remaining and why you stopped there.
```

---

## 2. Deep Bug Hunt / Root-Cause & Invariant Proving

Use when a production issue recurs, looks intermittent/flaky, or you want to kill an entire bug
class instead of patching one symptom.

```text
Goal:
Root-cause <SYMPTOM_OR_BUG> completely and eliminate the entire class of failure.

Mindset:
- Do not add defensive try/except bandages. Trace the exact causal chain from input to failure,
  list every implicit invariant this subsystem assumes, and either prove each holds or construct a
  failing counterexample.
- Work on a new git branch. Never touch `main`.

Step 1 — Lock a deterministic reproducer BEFORE editing code:
1. Reproduce <SYMPTOM_OR_BUG> in an automated test or standalone script outside `src/` that fails
   reliably on `main` for the true underlying reason (no mocked-away root cause), and lock it with
   `baseline_lock.py`.
2. Audit `git log` and sibling modules for every other site sharing the same faulty assumption.

Step 2 — Fix the root invariant & systematize coverage:
- Fix the structural cause cleanly while preserving public contracts.
- Convert the bug and every counterexample discovered into permanent regression or property tests.

Step 3 — Non-negotiable invariants:
- No swallowed errors, silent data corruption, or weakened validation.
- `<VERIFICATION_COMMANDS>` pass untouched.

Step 4 — Adversarial audit & proof report:
- Attack your own fix with concurrency, retries, partial failures, empty/huge/malformed inputs, and
  boundary values.
- Report: exact repro command, root cause with file/line evidence, every implicit invariant audited,
  failing repro before vs. passing after, and the structural ceiling (residual failure modes that
  require external/protocol changes and why to stop here).
```

---

## 3. Radical Codebase Deletion / Simplification

```text
Goal:
Delete 40–50% of the code in <TARGET_MODULES> while keeping 100% identical observable behavior and
public API.

Mindset:
- Use 50% LOC reduction as search pressure to collapse redundant abstractions, dead indirection,
  duplicated state machines, and obsolete shims — never code-golfing or sacrificing readability.
- Work on a new git branch. Never touch `main`.

Step 1 — Lock the behavioral baseline BEFORE deleting code:
1. Snapshot all public exports, API routes/schemas, CLI flags, config keys, and error codes outside
   `src/` and lock the snapshot with `baseline_lock.py`.
2. Add characterization tests for any untested public behavior in <TARGET_MODULES>.
3. Record baseline LOC, file count, and test pass count on `main`.

Step 2 — Collapse & simplify:
- Remove dead paths, merge redundant layers, replace unnecessary indirection with direct code, and
  tighten module boundaries.

Step 3 — Non-negotiable invariants:
- 100% public API, error format, and runtime behavior parity.
- Zero latency or memory regressions on hot paths.
- `<VERIFICATION_COMMANDS>` pass with zero removed or weakened behavioral assertions.

Step 4 — Adversarial audit & proof report:
- Grep repo-wide for every deleted symbol, env var, migration, or hook to confirm no external caller
  depends on it.
- Report: exact verification/repro command, before vs. after LOC and file count, architectural
  simplifications made, verification evidence, and the structural ceiling (what essential complexity
  stayed and why further deletion would hurt clarity or contracts).
```

---

## 4. Accuracy / Eval / Prompt-or-Pipeline Quality

```text
Goal:
Push <TASK_NAME> accuracy from <CURRENT_SCORE> to <TARGET_SCORE, e.g. 98–100%> on <EVAL_DATASET>
without degrading latency, cost, or non-target slices.

Mindset:
- Never hardcode fixes for specific failing examples. Diagnose systemic failure modes first, fix the
  underlying parsing/prompt/adjudication/merge mechanism, and prove generalization.
- Work on a new git branch. Never touch `main`.

Step 1 — Lock the eval harness & error taxonomy BEFORE editing code:
1. Run the unmodified eval suite on `main` across <N_TRIALS> trials (capturing stochastic variance),
   categorize every failure by root cause, and lock the harness/baseline with `baseline_lock.py`.
2. Enforce strict held-out discipline: zero heuristics, thresholds, or prompt strings tuned to
   memorized eval examples.

Step 2 — Attack dominant failure modes systematically:
- Prefer deterministic structural fixes first, prompt/context clarity second, and targeted fallback
  steps (invoked ONLY on detected conflict or low confidence) third.
- Track tokens, API calls, and wall time alongside accuracy.

Step 3 — Non-negotiable invariants:
- Zero regression on previously passing slices, languages, or document categories.
- Schema validity, grounding/citations, and graceful degradation on upstream errors stay intact.
- `<VERIFICATION_COMMANDS>` pass untouched.

Step 4 — Adversarial audit & proof report:
- Construct adversarial cases (cross-references, truncated inputs, missing fields, conflicting
  chunks, upstream errors) to stress-test the fix.
- Report: exact eval command, multi-trial before vs. after accuracy + cost/latency delta, failure
  breakdown, and remaining ceiling.
```

---

## 5. Reliability / Concurrency / Production Hardening

```text
Goal:
Harden <SERVICE_OR_WORKFLOW> under <STRESS_LOAD_AND_FAULTS> (concurrent bursts, mid-flight crashes,
upstream 429/5xx, restarts) with zero leaked resources, deadlocks, or corrupted state.

Mindset:
- Hunt systemic lifecycle, concurrency, and backpressure hazards rather than adding blind retries.
- Work on a new git branch. Never touch `main`.

Step 1 — Build & lock a stress + fault-injection harness outside `src/` BEFORE editing code:
- Exercise concurrent requests, duplicate inserts, mid-flight cancellations, upstream failures, and
  sustained multi-pass runs while measuring peak RSS, open connections/FDs, thread/process counts,
  and error rates, and SHA-lock the harness with `baseline_lock.py`.

Step 2 — Harden every lifecycle boundary:
- Audit locking/single-flight, cache byte bounds & TTLs, connection pool limits & idle expiry,
  cancellation propagation, forward-only idempotent state transitions, fork safety, and shutdown.

Step 3 — Non-negotiable invariants:
- Strictly bounded memory and disk usage under sustained load.
- Zero orphaned threads or child processes after shutdown.
- `<VERIFICATION_COMMANDS>` pass untouched.

Step 4 — Adversarial audit & proof report:
- Inject failures at every boundary (kill workers, expire idle sockets, race identical requests,
  supersede mid-flight) and verify clean recovery.
- Report: exact stress-harness repro command, every hazard found and fixed, before vs. after stress
  numbers, operational limits, and the structural ceiling (external dependency or hardware limits
  remaining and why to stop here).
```

---

## 6. Architecture Refactor / Subsystem Migration

```text
Goal:
Replace <LEGACY_SUBSYSTEM> with <NEW_ARCHITECTURE> achieving <TARGET_OUTCOME> while preserving
100% production parity and safe rolling deployment.

Mindset:
- Keep clean module boundaries and verify mixed-version rollout safety rather than shipping a big-bang
  rewrite without parity evidence.
- Work on a new git branch. Never touch `main`.

Step 1 — Define the boundary & lock a shadow parity harness BEFORE editing code:
- Record the exact contract (inputs, outputs, error codes, side effects, config/env vars).
- Build a parity test harness outside `src/` comparing old vs. new behavior on representative and
  adversarial data, and lock the harness and golden snapshot with `baseline_lock.py`.

Step 2 — Build behind clean boundaries:
- Enforce strict module ownership and dependency direction.
- Account for mixed-version rolling deploys (schema expand/contract, cache version bumps, fallback
  paths when state is written by an older pod).

Step 3 — Non-negotiable invariants:
- 100% parity on the Step 1 harness (or explicitly approved intentional deltas).
- Safe rolling deploy and clear rollback or roll-forward behavior.
- `<VERIFICATION_COMMANDS>` pass untouched.

Step 4 — Adversarial audit & proof report:
- Test mixed-version pod interactions, cold starts, and error paths.
- Report: exact parity-harness repro command, parity evidence, before/after metrics, rollout
  checklist, follow-up cleanup, and the structural ceiling (remaining legacy boundary or external
  constraint and why to stop here).
```
