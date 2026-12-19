# Reproducible Walkthrough (`examples/log-aggregator/`)

Instead of unverifiable claims from a private codebase, you can run this complete 5-stage Delulu
walkthrough locally in ~3 seconds with zero third-party packages:

```bash
python3 examples/log-aggregator/run_demo.py
```

And test the SHA-256 anti-cheat gate by simulating a tampered benchmark input:

```bash
python3 examples/log-aggregator/run_demo.py --demo-tamper
```

---

## The Problem

A synthetic pure-Python JSONL log-aggregation pipeline intentionally combines four classic
bottlenecks while ingesting 8,000 structured API request events (~12% duplicate retry IDs): it
deduplicates events preserving first-seen order, persists every unique event to SQLite, and
computes per-`(region, route_group)` counts, 5xx error totals, mean latency, and p95 latency.

---

## Walking Through the 5 Stages

### Stage 0 — Recon & Amdahl Gate
Profiling `baseline_pipeline.py` reveals four compounding bottlenecks inside the local Python + DB
layer (100% controllable CPU and local I/O):
1. **Quadratic deduplication (`O(N^2)`):** `if event_id in seen_ids:` scans a Python `list` of up
   to 7,054 IDs on every incoming event.
2. **Inner-loop overhead:** Redundant `json.loads(json.dumps(json.loads(line)))` round-trips and
   repeated top-level `re.sub` / `re.search` cache-lookup calls on every row.
3. **Per-row SQLite commits (`7,055` commits):** Calling `conn.commit()` inside the loop pays
   transaction commit overhead once per event.
4. **N+1 summary queries:** Re-querying SQLite per `(region, route_group)` after inserting all rows.

### Stage 1 — Freeze the Baseline BEFORE Editing Code
Before writing `optimized_pipeline.py`, `run_demo.py` runs `baseline_pipeline.py`, snapshots every
summary group and all `7,054` persisted SQLite rows into `golden.json`, and SHA-256 locks both the
input workload and golden snapshot:

```bash
python3 skills/delulu/scripts/baseline_lock.py lock \
  --manifest <scratch>/baseline.lock.json \
  <scratch>/events.jsonl <scratch>/golden.json
```

### Stage 2 — Architectural Redesign Under 0-Diff Invariant
`optimized_pipeline.py` replaces each bottleneck structurally:
- `O(1)` `set` deduplication instead of `O(N)` list scan.
- Module-level compiled regex objects (avoiding per-row top-level `re` lookup overhead) and
  single-pass `json.loads`.
- Single SQLite transaction using `conn.executemany(...)` (`7,055 → 1` commit).
- Single-pass in-memory group accumulation matching the exact `round(..., 3)` and p95 index formula.

### Stage 3 — Adversarial Self-Audit
Checks performed before accepting the result:
- **Exact row parity, not just summary parity:** `run_demo.py` reloads `golden.json` from disk and
  compares *every* one of the `7,054` persisted SQLite rows (keyed by `event_id`) plus all `24`
  summary groups, catching subtle duplicate tie-break bugs (`keep first` vs `keep last`).
- **Tamper test (`--demo-tamper`):** Dropping lines from `events.jsonl` *before* the optimized run
  triggers both `Baseline lock: FAIL (1/2 files intact)` and equivalence diff failures, exiting with
  code `1`.

### Stage 4 — Evidence & Structural Ceiling

Typical range on an Apple M3 Max (Python 3.12, 8,000 events / 7,054 unique rows; baseline time
varies significantly across machines and filesystems — e.g., macOS APFS vs. Linux ext4 vs. tmpfs —
because it is dominated by 7,055 SQLite rollback-journal commits):

| Metric | Baseline | Optimized | Delta |
| --- | ---: | ---: | ---: |
| `wall_time_s` | `~1.8–2.9` | **`~0.023–0.029`** | **`~70–100×` lower** |
| `events_per_sec` | `~2,800–4,500` | **`~270,000–350,000`** | **`~70–100×` higher** |
| `sql_commits` | `7,055` | **`1`** | **`7,055×` lower** |
| **Baseline lock** | — | **`PASS (2/2 files intact)`** | Untampered (reloaded from disk) |
| **Equivalence** | Reference | **`0 diffs / 7,080 checks`** | `7,054` rows + `24` groups + `2` totals |

*(Note: `run_demo.py` invokes `audit_report.py --skip-tests` because it is a standalone timing and
parity script rather than a pytest runner; run `pytest -v` for the full automated test suite.)*

**Illustrative structural ceiling (why to stop here):**
At `~23–29 ms` total, remaining local time is mostly C-level `json.loads` + SQLite `INSERT`. As an
illustrative stop-rule example, if this service ran behind a hypothetical `1,500 ms` upstream
LLM/API hop, even cutting the remaining `~25 ms` in half (`~12.5 ms`) would reduce total end-to-end
latency by `< 1%` (`~0.8%`), and eliminating all `25 ms` would save only `~1.6%`. The
structural-ceiling gate reminds you to stop here and move on to the next real bottleneck.
