"""Optimized log-aggregation pipeline (after Delulu waves — 0 output diffs).

Architectural changes (all verified against the SHA-locked golden snapshot):
  1. O(1) hash-set deduplication instead of O(N^2) list scan.
  2. Precompiled module-level regexes and single-pass JSON parsing.
  3. Batched SQLite executemany inside a single explicit transaction (1 commit instead of N+1).
  4. In-memory single-pass group accumulation matching exact baseline rounding and p95 indexing.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

_NUMERIC_SEGMENT = re.compile(r"/\d+")
_TRACE_ID = re.compile(r"trace=(tr_\d+)")


def run_optimized(lines: list[str], db_path: Path) -> dict[str, Any]:
    if db_path.exists():
        db_path.unlink()

    seen_ids: set[str] = set()
    rows_to_insert: list[tuple[str, str, str, int, float, str]] = []
    grouped_latencies: dict[tuple[str, str], list[float]] = defaultdict(list)
    grouped_errors: dict[tuple[str, str], int] = defaultdict(int)

    loads = json.loads
    sub_num = _NUMERIC_SEGMENT.sub
    search_trace = _TRACE_ID.search

    for line in lines:
        parsed = loads(line)
        event_id: str = parsed["event_id"]
        if event_id in seen_ids:
            continue
        seen_ids.add(event_id)

        raw_route: str = parsed["route"]
        q_idx = raw_route.find("?")
        clean_route = raw_route[:q_idx] if q_idx != -1 else raw_route
        route_group = sub_num("/:id", clean_route)

        trace_match = search_trace(parsed["message"])
        trace_id = trace_match.group(1) if trace_match else "none"

        region: str = parsed["region"]
        status = int(parsed["status"])
        latency_ms = float(parsed["latency_ms"])

        rows_to_insert.append((event_id, region, route_group, status, latency_ms, trace_id))
        group_key = (region, route_group)
        grouped_latencies[group_key].append(latency_ms)
        if status >= 500:
            grouped_errors[group_key] += 1

    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.execute("PRAGMA synchronous = NORMAL")
    sql_commits = 0
    conn.execute("BEGIN")
    try:
        conn.execute(
            """
            CREATE TABLE events (
                event_id TEXT PRIMARY KEY,
                region TEXT NOT NULL,
                route_group TEXT NOT NULL,
                status INTEGER NOT NULL,
                latency_ms REAL NOT NULL,
                trace_id TEXT NOT NULL
            )
            """
        )
        conn.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)", rows_to_insert)
        conn.execute("COMMIT")
        sql_commits += 1
    except BaseException:
        conn.execute("ROLLBACK")
        conn.close()
        raise
    stored_rows = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    conn.close()

    summary: dict[str, dict[str, Any]] = {}
    for region, route_group in sorted(grouped_latencies):
        latencies = sorted(grouped_latencies[(region, route_group)])
        p95_idx = min(len(latencies) - 1, int(0.95 * (len(latencies) - 1)))
        key = f"{region}|{route_group}"
        summary[key] = {
            "count": len(latencies),
            "errors_5xx": grouped_errors[(region, route_group)],
            "avg_latency_ms": round(sum(latencies) / len(latencies), 3),
            "p95_latency_ms": round(latencies[p95_idx], 3),
        }

    return {
        "unique_events": len(rows_to_insert),
        "stored_rows": stored_rows,
        "sql_commits": sql_commits,
        "groups": summary,
    }
