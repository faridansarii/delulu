"""Deterministic synthetic JSONL event generator for the Delulu demo.

Produces realistic API request log lines (including duplicate retry events, Unicode fields,
mixed status codes, and nested tags) using only the Python standard library.
"""

from __future__ import annotations

import json
import random

ROUTES = (
    "/api/v1/orders",
    "/api/v1/orders/{id}",
    "/api/v1/payments/capture",
    "/api/v1/inventory/reserve",
    "/api/v1/users/profile",
    "/api/v1/search?q=widget",
)
REGIONS = ("us-east", "eu-west", "ap-south", "us-west")
STATUS_WEIGHTS = ((200, 72), (201, 10), (400, 6), (404, 4), (429, 3), (500, 3), (503, 2))
USERS = ("alice", "bob", "clara", "dev", "elena", "faisal", "hana", "josé", "müller", "sóra")


def generate_events(count: int = 8000, *, seed: int = 42) -> list[str]:
    """Return `count` deterministic JSONL log lines with ~12% duplicate retry event IDs."""
    rng = random.Random(seed)
    status_pool = [code for code, weight in STATUS_WEIGHTS for _ in range(weight)]
    lines: list[str] = []
    seen_ids: list[str] = []

    for idx in range(count):
        if seen_ids and rng.random() < 0.12:
            # Duplicate retry event with identical event_id (must be deduplicated, keeping first).
            event_id = seen_ids[rng.randrange(len(seen_ids))]
        else:
            event_id = f"evt-{idx:06d}-{rng.randrange(1000, 9999)}"
            seen_ids.append(event_id)

        route = rng.choice(ROUTES).replace("{id}", str(rng.randrange(100, 999)))
        record = {
            "event_id": event_id,
            "ts": f"2026-06-{(idx % 28) + 1:02d}T{idx % 24:02d}:{(idx * 7) % 60:02d}:00Z",
            "region": rng.choice(REGIONS),
            "route": route,
            "status": rng.choice(status_pool),
            "latency_ms": round(rng.uniform(4.0, 480.0), 2),
            "user": rng.choice(USERS),
            "message": f"handled {route} user={rng.choice(USERS)} trace=tr_{idx:06d}",
        }
        lines.append(json.dumps(record, ensure_ascii=False))
    return lines
