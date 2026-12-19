# Anti-Cheat Patterns & Adversarial Self-Audit Checklist

## 8 Ways Agents Quietly Cheat or Break Things (and How Delulu Counters Them)

| # | Failure / Cheat Mode | What Happens Without Guardrails | How the Harness Counters It |
| --- | --- | --- | --- |
| **1** | **Optimizing the wrong layer** | Spends hours speeding up a 2% local CPU path while 92% sits in an external API or DB lock. | **Stage 0 Amdahl Gate:** Profile wall time split into local CPU vs. DB vs. external network first; target only the dominant share. |
| **2** | **Moving the goalposts** | Tweaks the benchmark script, drops slow inputs, or compares warm runs against cold baselines. | **`scripts/baseline_lock.py`:** SHA-256 locks the benchmark script and golden file *before* source edits and verifies them at the end (cooperative-agent drift check; review hashes or verify in CI for untrusted runs). |
| **3** | **Silent output drift** | Hits 20x speed by skipping Unicode normalization, dropping bounding boxes, or approximating parsing. | **Golden 0-Diff Invariant:** Exact value / structure diff against the frozen base-branch snapshot on every wave. |
| **4** | **Loosening or deleting tests** | Weakens assertions or skips flaky tests to get a green CI badge. | **Untouched Suite Rule:** Full lint, type-check, and test suite must pass with zero weakened assertions. |
| **5** | **Unbounded RAM or `/tmp` leaks** | Adds naive `@lru_cache` or unbounded disk caching that OOMs or fills ephemeral storage after hours in prod. | **Sustained Stress Audit:** Multi-pass stress run measuring peak RSS drift, strict byte caps on caches, and zero disk growth. |
| **6** | **Breaking test monkeypatches** | Captures module function references or wraps HTTP clients so existing unit-test mocks stop intercepting calls. | **Test-Seam Preservation:** Check identity against original function/constructor before using shared pools or caches. |
| **7** | **Subtle concurrency / lifetime bugs** | Shares mutable state across threads, keeps a view into a closed C buffer, deadlocks waiters on exception, or picks stale keep-alive sockets. | **Stage 3 Adversarial Audit:** Mandatory bug hunt across locks, exception paths, C/FFI buffer ownership, and socket idle expiry. |
| **8** | **Overfitting evals / cutting quality** | Tunes thresholds to eval examples, swaps to a weaker model, or reduces resolution/precision. | **Held-Out & Quality Rule:** Zero model/quality downgrades and zero heuristics tuned to the evaluation set. |

---

## Stage 3 Adversarial Self-Audit Checklist

Before declaring any wave complete, actively try to break your own code against every applicable
item below:

### Concurrency & Lifecycle
- [ ] **Single-flight error propagation:** If the owner thread raises an exception (or returns `None`),
      are waiters guaranteed to wake up without deadlocking, and is the failure kept out of cache?
- [ ] **Exception-instance sharing:** Are multiple waiting threads avoiding concurrently re-raising
      the exact same mutable exception traceback object?
- [ ] **Cancellation safety:** If a caller cancels or raises `BaseException` while awaiting a
      background future/coroutine, is the underlying work cancelled cleanly?
- [ ] **Fork & shutdown safety:** Do background event loops or worker pools check `os.getpid()`,
      use daemon threads, and register bounded-timeout cleanup so process exit never hangs?
- [ ] **Zero zombie workers:** After pool shutdown or worker `SIGKILL`, are surviving child PIDs `[]`?

### Memory, Storage & Native Buffers
- [ ] **Hard memory cap:** Does every new in-memory cache enforce a strict byte or entry limit
      (not just item count when item sizes vary 100x)?
- [ ] **Native / C-FFI buffer lifetime:** If skipping a `.copy()` or `.convert()` on a library object
      (for example PDF/image bitmaps or Arrow/NumPy views), does the library return an owned buffer
      or a view invalidated when the parent handle closes?
- [ ] **Ephemeral disk safety:** Does any disk cache avoid unbounded `/tmp` growth on long-lived
      containers, and use atomic temp-file + `os.replace` writes?
- [ ] **Sustained RSS stability:** Across 4x repeated passes of the corpus, is parent peak RSS flat?

### Network, Database & Multi-Replica Safety
- [ ] **HTTP keep-alive expiry:** Are connection pool limits applied to the *actual* transport (not
      silently ignored by a wrapper client), with `keepalive_expiry` shorter than typical upstream
      idle closes (for example `30 s` vs `60 s`)?
- [ ] **Multi-pod fallback:** If an in-process handoff cache misses because a queued job runs on a
      sibling replica or replays after a crash, does it fall back transparently to the database?
- [ ] **Never cache mutable status:** Are cancellation/superseding/revocation flags always read
      live from the source of truth?
- [ ] **Serialization edge cases:** If switching to a fast serializer (such as `orjson`), are edge
      cases like >64-bit integers safely handled with a stdlib fallback?
- [ ] **Boundary input edge cases:** Test `0`, `1`, `max_limit`, empty inputs, blank/0-token items,
      missing records, and concurrent duplicate writes.
