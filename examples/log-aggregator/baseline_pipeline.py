"""Naive baseline log-aggregation pipeline (before Delulu optimization).

Contains four classic real-world bottlenecks:
  1. O(N^2) linear list scan for duplicate event_id removal.
  2. Redundant JSON parse->dump->parse round-trips and top-level regex lookups inside the loop.
  3. Per-row SQLite transaction commits (one fsync/commit per event).
  4. Re-querying SQLite per region/route instead of single-pass aggregation.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any


def run_baseline(lines: list[str], db_path: Path) -> dict[str, Any]:
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA synchronous = NORMAL")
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
    conn.commit()

    seen_ids: list[str] = []  # Bottleneck 1: O(N) membership check per row -> O(N^2) total
    sql_commits = 1
    unique_count = 0

    for line in lines:
        # Bottleneck 2: redundant parse -> dump -> parse + per-line top-level regex lookups
        parsed = json.loads(json.dumps(json.loads(line)))
        event_id = parsed["event_id"]
        if event_id in seen_ids:
            continue
        seen_ids.append(event_id)

        route_group = re.sub(r"/\d+", "/:id", parsed["route"].split("?")[0])
        trace_match = re.search(r"trace=(tr_\d+)", parsed["message"])
        trace_id = trace_match.group(1) if trace_match else "none"

        # Bottleneck 3: one commit per row
        conn.execute(
            "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)",
            (
                event_id,
                parsed["region"],
                route_group,
                int(parsed["status"]),
                float(parsed["latency_ms"]),
                trace_id,
            ),
        )
        conn.commit()
        sql_commits += 1
        unique_count += 1

    # Bottleneck 4: separate SQL scans per distinct (region, route_group)
    groups = conn.execute(
        "SELECT DISTINCT region, route_group FROM events ORDER BY region, route_group"
    ).fetchall()
    summary: dict[str, dict[str, Any]] = {}
    for region, route_group in groups:
        rows = conn.execute(
            "SELECT status, latency_ms FROM events WHERE region = ? AND route_group = ?",
            (region, route_group),
        ).fetchall()
        latencies = sorted(r[1] for r in rows)
        errors = sum(1 for r in rows if r[0] >= 500)
        p95_idx = min(len(latencies) - 1, int(0.95 * (len(latencies) - 1)))
        key = f"{region}|{route_group}"
        summary[key] = {
            "count": len(rows),
            "errors_5xx": errors,
            "avg_latency_ms": round(sum(latencies) / len(latencies), 3),
            "p95_latency_ms": round(latencies[p95_idx], 3),
        }

    stored_rows = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    conn.close()
    return {
        "unique_events": unique_count,
        "stored_rows": stored_rows,
        "sql_commits": sql_commits,
        "groups": summary,
    }
