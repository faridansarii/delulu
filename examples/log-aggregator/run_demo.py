#!/usr/bin/env python3
"""Self-contained runnable synthetic demo of the Delulu SHA-checked harness.

Runs in ~2-3 seconds with zero third-party packages:
  1. Generates a deterministic 8,000-event JSONL workload on disk.
  2. Benchmarks the naive baseline from `events.jsonl` and writes a golden output snapshot.
  3. SHA-256 locks `events.jsonl` + `golden.json` using `skills/delulu/scripts/baseline_lock.py`.
  4. Re-reads `events.jsonl`, benchmarks the optimized implementation, reloads `golden.json`,
     and checks per-row and per-group value parity across all unique SQLite rows.
  5. Verifies the baseline lock and renders a gated report via `skills/delulu/scripts/audit_report.py`.

Pass `--demo-tamper` to truncate `events.jsonl` to 100 lines before the optimized run, showing both
the SHA-256 baseline lock and the golden equivalence gate catch a faked speedup (exit code 1).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

EXAMPLE_DIR = Path(__file__).resolve().parent
REPO_ROOT = EXAMPLE_DIR.parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "delulu" / "scripts"

for p in (EXAMPLE_DIR, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import audit_report
import baseline_lock
import baseline_pipeline
import dataset
import optimized_pipeline


def _dump_db_rows(db_path: Path) -> list[list[Any]]:
    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT event_id, region, route_group, status, latency_ms, trace_id "
        "FROM events ORDER BY event_id"
    ).fetchall()
    conn.close()
    return [list(row) for row in rows]


def _count_diffs(golden: dict[str, Any], candidate: dict[str, Any]) -> tuple[int, int]:
    """Return (diffs, items_checked) across counts, summary groups, and persisted SQLite rows."""
    diffs = 0
    checked = 2
    if golden["unique_events"] != candidate["unique_events"]:
        diffs += 1
    if golden["stored_rows"] != candidate["stored_rows"]:
        diffs += 1
    all_keys = set(golden["groups"]) | set(candidate["groups"])
    checked += len(all_keys)
    for key in all_keys:
        if golden["groups"].get(key) != candidate["groups"].get(key):
            diffs += 1
    golden_rows = {row[0]: row for row in golden["db_rows"]}
    cand_rows = {row[0]: row for row in candidate["db_rows"]}
    all_ids = set(golden_rows) | set(cand_rows)
    checked += len(all_ids)
    for event_id in all_ids:
        if golden_rows.get(event_id) != cand_rows.get(event_id):
            diffs += 1
    return diffs, checked


def run_demo(*, events: int = 8000, demo_tamper: bool = False, fmt: str = "markdown") -> int:
    if not isinstance(events, int) or isinstance(events, bool) or events < 1:
        raise ValueError(f"events must be an integer >= 1 (got {events!r}).")
    lines = dataset.generate_events(count=events, seed=42)

    with tempfile.TemporaryDirectory(prefix="delulu-demo-") as tmp:
        scratch = Path(tmp)
        workload_file = scratch / "events.jsonl"
        golden_file = scratch / "golden.json"
        lock_file = scratch / "baseline.lock.json"
        baseline_file = scratch / "baseline.json"
        candidate_file = scratch / "candidate.json"
        base_db = scratch / "baseline.sqlite"
        opt_db = scratch / "optimized.sqlite"

        workload_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        # Stage 1: Capture baseline + golden snapshot from the locked workload BEFORE optimization.
        base_lines = workload_file.read_text(encoding="utf-8").splitlines()
        t0 = time.perf_counter()
        base_out = baseline_pipeline.run_baseline(base_lines, base_db)
        base_wall = time.perf_counter() - t0
        base_rows = _dump_db_rows(base_db)

        golden_payload = {
            "unique_events": base_out["unique_events"],
            "stored_rows": base_out["stored_rows"],
            "groups": base_out["groups"],
            "db_rows": base_rows,
        }
        golden_file.write_text(json.dumps(golden_payload, sort_keys=True), encoding="utf-8")

        # Lock the workload and golden snapshot with SHA-256.
        baseline_lock.lock_files(lock_file, [workload_file, golden_file], root=scratch)

        if demo_tamper:
            # Simulate quietly dropping lines from the locked workload before timing to fake speed.
            keep_n = min(100, len(lines) // 2)
            tampered_text = ("\n".join(lines[:keep_n]) + "\n") if keep_n > 0 else ""
            workload_file.write_text(tampered_text, encoding="utf-8")

        # Stage 2: Read workload + golden snapshot from disk and verify 0-diff equivalence.
        opt_lines = workload_file.read_text(encoding="utf-8").splitlines()
        t0 = time.perf_counter()
        opt_out = optimized_pipeline.run_optimized(opt_lines, opt_db)
        opt_wall = time.perf_counter() - t0
        opt_rows = _dump_db_rows(opt_db)

        locked_golden = json.loads(golden_file.read_text(encoding="utf-8"))
        cand_payload = {
            "unique_events": opt_out["unique_events"],
            "stored_rows": opt_out["stored_rows"],
            "groups": opt_out["groups"],
            "db_rows": opt_rows,
        }
        diffs, items_checked = _count_diffs(locked_golden, cand_payload)

        baseline_metrics = {
            "metrics": {
                "wall_time_s": round(base_wall, 4),
                "events_per_sec": round(len(base_lines) / base_wall, 1),
                "sql_commits": base_out["sql_commits"],
            }
        }
        candidate_metrics: dict[str, Any] = {
            "metrics": {
                "wall_time_s": round(opt_wall, 4),
                "events_per_sec": round(len(opt_lines) / opt_wall, 1),
                "sql_commits": opt_out["sql_commits"],
            },
            "equivalence": {"diffs": diffs, "items_checked": items_checked},
        }
        if diffs == 0:
            candidate_metrics["ceiling"] = (
                "Illustrative stop rule: remaining local time (~25 ms) is mostly C-level SQLite "
                "INSERT + JSON parsing; behind a hypothetical 1,500 ms upstream LLM/API hop, "
                "even cutting the remaining ~25 ms in half (~12.5 ms) saves < 1% (~0.8%) and "
                "eliminating it entirely saves ~1.6%."
            )
        baseline_file.write_text(json.dumps(baseline_metrics, indent=2), encoding="utf-8")
        candidate_file.write_text(json.dumps(candidate_metrics, indent=2), encoding="utf-8")

        # Stage 4: Verify lock + 0-diff gates and emit report (--skip-tests: demo has no pytest run).
        return audit_report.main(
            [
                "--lock",
                str(lock_file),
                "--baseline",
                str(baseline_file),
                "--candidate",
                str(candidate_file),
                "--skip-tests",
                "--format",
                fmt,
            ]
        )


def _positive_int(raw: str) -> int:
    try:
        val = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid int value: {raw!r}") from exc
    if val < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1 (got {val})")
    return val


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the reproducible Delulu demo.")
    parser.add_argument(
        "--events", type=_positive_int, default=8000, help="Number of synthetic log events (>= 1)."
    )
    parser.add_argument(
        "--demo-tamper",
        action="store_true",
        help="Truncate locked events.jsonl before timing to demonstrate lock + diff gate failures.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "tsv", "json"),
        default="markdown",
        help="Report format (default: markdown).",
    )
    args = parser.parse_args(argv)
    return run_demo(events=args.events, demo_tamper=args.demo_tamper, fmt=args.format)


if __name__ == "__main__":
    raise SystemExit(main())
