---
name: delulu
description: "Delusional prompting engineering harness for 10x-100x performance speedups, root-cause bug hunting, radical codebase deletion, eval and accuracy gains, concurrency hardening, and subsystem migrations. Supports two modes — draft a repo-grounded high-leverage prompt (/delulu draft) or execute the full 5-stage loop end-to-end (/delulu run) with an Amdahl's Law pre-check, cooperative SHA-256 baseline/golden drift checks, strict 0-diff invariants, self-audit checklist, and structural-ceiling stop rule. Use when the user invokes /delulu, asks to be delusional, wants a 10x or 100x speedup, wants to delete half a module safely, or wants an ambitious engineering task grounded with explicit verification rails."
license: MIT
metadata:
  version: "1.0.0"
---

# Delulu — SHA-Checked Engineering Harness

Turn ambitious, "slightly delusional" engineering asks (*10x–100x faster*, *delete half the code*,
*kill the entire bug class*) into verified, reviewable engineering wins — without broken edge cases,
silent output drift, or silently altered benchmarks.

```text
Oversized Search Target  +  Architectural Permission  +  SHA-Checked Baseline (Cooperative)
  +  Non-Negotiable Invariants  +  Adversarial Self-Audit  +  Structural Ceiling
```

> **The point is the search, not the literal number.** Asking for "faster" settles for the first
> 15% patch. Pairing a 10x–100x target with a SHA-checked 0-diff baseline pushes real profiling,
> architectural redesign, and honest measurement of the remaining ceiling.

---

## Mode Selection

Determine which mode the user wants from their request (invoked via `/delulu draft` / `/delulu run`
in agents that expose skills as slash commands, or via natural-language request):

- **Draft Mode (`/delulu draft <task>` or "write/draft a prompt for ..."):** Run **Stage 0**
  (Codebase Recon + Amdahl Gate), assemble both prompt variants (Raw Blunt and Structured Loop),
  validate against the **7-Point Quality Gate**, output the prompt, and stop (offer to run it).
- **Run Mode (`/delulu run <task>` or "run delulu on ..." / direct execution request):** Execute
  **Stages 0 → 4** end-to-end on a new git branch, locking the baseline with
  `scripts/baseline_lock.py` and verifying results with `scripts/audit_report.py`.
- If the mode is ambiguous, run Stage 0 first, present the grounded target + invariants, and ask
  in one line whether to **draft only** or **run now**.

---

## Stage 0: 2-Minute Codebase Recon & Amdahl Gate (Both Modes)

Never prompt or optimize blind. Inspect the workspace first so every path, command, limit, and
target is grounded in reality:

1. **Classify the archetype** (load [references/archetypes.md](./references/archetypes.md) for the
   matching template and proof recipe):
   - **Performance / Speedup** (`10x–100x` latency, throughput, or cost reduction)
   - **Bug Hunt & Invariant Proving** (eliminate an entire bug class + property tests)
   - **Radical Deletion / Simplification** (cut `40–50%` LOC with zero behavior drift)
   - **Accuracy / Eval Quality** (`95–100%` pass rate under strict held-out discipline)
   - **Reliability / Concurrency Hardening** (zero races, memory/FD leaks, or zombie workers)
   - **Architecture Refactor / Migration** (subsystem replacement with parity snapshot)
2. **Pull real verification commands:** Read `pyproject.toml`, `package.json`, `Cargo.toml`,
   `Makefile`, or `.github/workflows/` for exact test, lint, type-check, and migration commands.
3. **Pull real production limits:** Check `k8s/`, `Dockerfile`, `fly.toml`, or config modules for
   CPU, memory, timeout, connection-pool, concurrency, and health-probe constraints.
4. **Check safety boundaries:** Confirm whether `main` auto-deploys, whether migrations are
   roll-forward-only, and what module import boundaries exist.
5. **Run the Amdahl's Law Gate:** Separate **controllable local work** (CPU, locks, GIL, SQL
   round-trips, serialization, redundant renders/fetches) from **external fixed walls** (third-party
   API RTT, upstream model generation). Aim the oversized target at the layer that actually holds
   the dominant share — never optimize a 2% slice when 95% sits in an untouched external hop.
6. **Locate real representative inputs:** Prefer real fixtures, production-like workloads, or
   held-out datasets over toy 1-item synthetic tests.

---

## Draft Mode Procedure (`/delulu draft`)

After Stage 0, read [references/archetypes.md](./references/archetypes.md) and draft two ready-to-use
versions (or the specific format requested):

1. **Raw Blunt Mode (10–15 lines):** High-signal, minimal scaffolding for interactive frontier runs
   (Archetype 1 includes a full written Raw Blunt template; for Archetypes 2–6, compress the
   Structured Loop template into 10–15 lines following Archetype 1's pattern).
2. **Structured Loop Mode (4-step harness):** Full operational runbook for production repos,
   multi-wave campaigns, or handing to another engineer/agent.

Every drafted prompt must include all **6 mandatory blocks**:
1. Concrete goal + oversized search target tied to a measurable metric and real workload.
2. Explicit architectural permission + branch safety (work on a new branch; never touch `main`).
3. Frozen benchmark & golden baseline captured **outside `src/`** *before* editing product code.
4. Real profiling / root-cause diagnosis before every wave (revert changes without measured gain).
5. Non-negotiable hard invariants (exact output equivalence, operational/RAM/health bounds,
   untouched lint/type/test suite, held-out anti-overfit rule).
6. Adversarial self-audit + 4-part evidence report (repro command, raw phase numbers, 0-diff
   evidence, and structural-ceiling stop explanation).

Before returning the prompt, check the **7-Point Quality Gate**:
- [ ] Names real files, metrics, and representative inputs.
- [ ] Amdahl-checked (targets the actual dominant layer).
- [ ] Requires freezing baseline + golden snapshot before any source edit.
- [ ] Explicitly prohibits cheating (no harness edits, no loosened tests, no quality/model downgrades).
- [ ] Encodes real production limits (RAM, CPU, concurrency, durability, health checks, branch).
- [ ] Mandates an adversarial break-your-own-code pass.
- [ ] Requires independently re-runnable evidence and a structural-ceiling report.

---

## Run Mode Procedure (`/delulu run`)

After completing Stage 0, execute Stages 1 → 4 in order (completing the 5-stage loop) on a dedicated
git branch (never commit directly to `main`).

### Stage 1 — Lock the Frozen Baseline BEFORE Editing Source Code
1. Create a standalone benchmark, reproducer, or eval harness **outside `src/`** (for example in a
   temporary or scratch directory ignored by git).
2. Run it uncontended against the unmodified base branch to capture:
   - Baseline metrics JSON (wall time by phase, throughput, query/API counts, peak RSS, health
     latency, or failure repro / accuracy score).
   - A golden output snapshot covering every output field that must remain identical.
3. Record SHA-256 hashes of the harness and golden snapshot using the local stdlib script
   `scripts/baseline_lock.py` available alongside this skill:
   ```bash
   python3 <skill_dir>/scripts/baseline_lock.py lock \
     --manifest <scratch>/baseline.lock.json \
     <scratch>/bench.py <scratch>/golden.json
   ```
   Do not modify locked files after this point. If a harness bug is discovered, disclose it,
   re-measure on the unmodified base branch, and create a fresh lock.
   *Scope note:* `baseline_lock.py` is a cooperative local drift check (not hostile-agent
   protection, since an agent with workspace write access can recompute local SHA-256 hashes). For
   high-stakes or untrusted runs, have a human review the recorded lock hash or re-verify in CI
   against the unmodified base commit.

### Stage 2 — Profile & Iterate in Disciplined Waves
1. Profile with real tools (`cProfile`, `py-spy`, phase timers, SQL query listeners, RSS trackers)
   before each wave.
2. Attack the largest remaining bottleneck first. Prefer architectural wins (algorithmic complexity,
   parallelism, batching, pipelining, connection pooling, bounded single-flight caching, eliminating
   redundant round-trips) over cosmetic micro-tweaks.
3. After every wave, run uncontended verification:
   - Re-run the locked harness and assert **0 diffs** against the frozen golden snapshot.
   - Run the project's full lint, type-check, and test suite with zero loosened assertions.
   - Revert any change that adds complexity without clear measured gain.

### Stage 3 — Adversarial Self-Audit
Consult [references/anti-cheat-and-audit.md](./references/anti-cheat-and-audit.md) and actively try
to break your own implementation before claiming victory:
- Concurrency & race conditions (shared mutable state, double-checked locks, single-flight error
  paths, cancellation leaks).
- Memory & disk safety (hard caps on caches, flat RSS across sustained multi-pass stress runs, zero
  `/tmp` bloat, zero surviving child processes/threads after shutdown).
- Lifetime & boundary hazards (C-buffer views closed too early, stale keep-alive sockets,
  fork-safety, module import boundaries).
- Test-seam preservation (caches/pools bypass cleanly when tests monkeypatch functions or clients).

### Stage 4 — Evidence & Structural Ceiling Report
1. Check for baseline drift and generate the fail-closed comparison using `scripts/baseline_lock.py`
   and `scripts/audit_report.py` (every baseline metric must remain present as a finite number in
   `candidate.json` — do not drop or replace regressed metrics such as `peak_rss_mb`):
   ```bash
   python3 <skill_dir>/scripts/baseline_lock.py verify --manifest <scratch>/baseline.lock.json
   python3 <skill_dir>/scripts/audit_report.py \
     --lock <scratch>/baseline.lock.json \
     --baseline <scratch>/baseline.json \
     --candidate <scratch>/candidate.json
   ```
   Remember that `verify` checks local drift for cooperative runs rather than providing adversarial
   cryptographic proof; include the repro command and lock manifest hash so a reviewer or CI job can
   re-check independently against the base branch.
2. Present four concrete deliverables:
   - **Repro command:** Exact unmodified command the user can run independently.
   - **Before vs. after table:** Raw numbers by phase, peak RSS, and query/call counts.
   - **Equivalence & suite evidence:** Explicit 0-diff result + lint, type-check, and test pass/error counts.
   - **Structural ceiling:** What now dominates remaining time/cost/complexity (for example external
     network RTT or model latency) and why stopping here is the right engineering call.

---

## References (Loaded On Demand)
- [references/archetypes.md](./references/archetypes.md) — Templates and proof recipes for all 6 task archetypes.
- [references/anti-cheat-and-audit.md](./references/anti-cheat-and-audit.md) — 8 agent cheat/failure modes and adversarial audit checklist.
- [references/case-study.md](./references/case-study.md) — Reproducible end-to-end walkthrough (`examples/log-aggregator/`) demonstrating every stage and gate in action.
