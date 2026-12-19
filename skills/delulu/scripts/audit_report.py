#!/usr/bin/env python3
"""Gated before/after audit report generator for the Delulu engineering harness.

Verifies (fail-closed by default):
  1. The SHA-256 baseline lock manifest is provided and intact (unless --no-lock is passed).
  2. Output equivalence is provided and has 0 diffs (unless --allow-delta is explicitly passed).
  3. Test suite results are provided with >= 1 passed, 0 failed, and 0 errors (unless --skip-tests).
  4. Metrics comparison contract: both baseline.metrics and candidate.metrics must be non-empty
     JSON objects mapping metric names to finite numbers (excluding booleans, NaN, and +/-Inf),
     and every baseline metric key must remain present as a finite number in candidate.metrics
     (additional finite candidate-only metrics are allowed for display).
  5. Finite, positive peak RSS is within a finite, positive --max-rss-mb cap when specified.

Outputs a clean Markdown, TSV (Slack-ready), or JSON comparison table and exits 0 only when
every active gate passes. Zero external dependencies; no network calls.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

# Support both direct script execution and package/test import.
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import baseline_lock

_HIGHER_IS_BETTER_TOKENS = (
    "per_sec",
    "per_s",
    "throughput",
    "rps",
    "qps",
    "ops",
    "accuracy",
    "pass_rate",
    "score",
    "hit_rate",
    "coverage",
    "recall",
    "precision",
    "f1",
)
_LOWER_IS_BETTER_TOKENS = (
    "_s",
    "_ms",
    "_us",
    "_ns",
    "wall",
    "latency",
    "time",
    "duration",
    "rss",
    "mem",
    "memory",
    "bytes",
    "_mb",
    "_gb",
    "queries",
    "sql",
    "calls",
    "tokens",
    "cost",
    "loc",
    "lines",
    "errors",
    "diffs",
    "retries",
)


def _direction_for(metric_name: str, overrides: dict[str, str]) -> str:
    if metric_name in overrides:
        return overrides[metric_name]
    lower = metric_name.lower()
    if any(token in lower for token in _HIGHER_IS_BETTER_TOKENS):
        return "higher"
    if any(token in lower for token in _LOWER_IS_BETTER_TOKENS):
        return "lower"
    return "lower"


def _format_num(value: float) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return f"{value:,}"
    if abs(value) >= 100:
        return f"{value:,.1f}"
    if abs(value) >= 10:
        return f"{value:.2f}"
    return f"{value:.3f}"


def _format_delta(before: float, after: float, direction: str) -> str:
    if before == after:
        return "0% (unchanged)"
    if before == 0:
        return f"{after - before:+.3g}"
    if direction == "lower":
        if before > 0 and after > 0:
            ratio = before / after
            if not math.isfinite(ratio):
                return ">max x lower"
            if ratio >= 1.5:
                return f"{ratio:.1f}x lower"
        pct = (after - before) / abs(before) * 100.0
        if not math.isfinite(pct):
            return ">max (+)" if after > before else ">max (-)"
        return f"{pct:+.1f}%"
    if before > 0 and after > 0:
        ratio = after / before
        if not math.isfinite(ratio):
            return ">max x higher"
        if ratio >= 1.5:
            return f"{ratio:.1f}x higher"
    pct = (after - before) / abs(before) * 100.0
    if not math.isfinite(pct):
        return ">max (+)" if after > before else ">max (-)"
    return f"{pct:+.1f}%"


def _safe_str(value: Any) -> str:
    try:
        return str(value)
    except ValueError:
        return "<int exceeds string digit limit>"


def _safe_repr(value: Any) -> str:
    try:
        return repr(value)
    except ValueError:
        return "<int exceeds string digit limit>"


def _json_safe(value: Any, *, _depth: int = 0) -> Any:
    if _depth > 200:
        return "<nested depth limit exceeded>"
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, int) and not isinstance(value, bool):
        try:
            str(value)
        except ValueError:
            return "<int exceeds string digit limit>"
    if isinstance(value, dict):
        return {str(k): _json_safe(v, _depth=_depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(item, _depth=_depth + 1) for item in value]
    return value


def _is_finite_number(value: Any) -> bool:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def evaluate_audit(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    *,
    lock_path: Path | None = None,
    root: Path | None = None,
    require_lock: bool = True,
    allow_delta: bool = False,
    require_tests: bool = True,
    max_rss_mb: float | None = None,
    directions: dict[str, str] | None = None,
) -> dict[str, Any]:
    overrides = directions or {}
    gate_failures: list[str] = []

    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        gate_failures.append("Both baseline and candidate inputs must be JSON objects.")
        baseline = baseline if isinstance(baseline, dict) else {}
        candidate = candidate if isinstance(candidate, dict) else {}

    lock_report: dict[str, Any] | None = None
    if lock_path is not None:
        effective_root = root if root is not None else lock_path.resolve().parent
        try:
            lock_report = baseline_lock.verify_manifest(lock_path, root=effective_root)
        except baseline_lock.BaselineLockError as exc:
            lock_report = {
                "ok": False,
                "error": str(exc),
                "checked": 0,
                "verified": [],
                "failures": [{"path": str(lock_path), "status": "LOCK_ERROR", "detail": str(exc)}],
            }
            gate_failures.append(f"Baseline lock verification failed: {exc}")
        else:
            if not lock_report["ok"]:
                n_issues = len(lock_report.get("failures", []))
                gate_failures.append(f"Baseline lock verification failed ({n_issues} issue(s)).")
    elif require_lock:
        gate_failures.append(
            "Baseline lock gate failed: no --lock manifest provided (pass --no-lock to opt out)."
        )

    equiv = candidate.get("equivalence")
    if equiv is None:
        if not allow_delta:
            gate_failures.append(
                "Equivalence gate failed: missing 'equivalence' object "
                "(pass --allow-delta to opt out)."
            )
    elif not isinstance(equiv, dict):
        gate_failures.append("Equivalence gate failed: 'equivalence' must be a JSON object.")
    else:
        diffs = equiv.get("diffs")
        if not isinstance(diffs, int) or isinstance(diffs, bool) or diffs < 0:
            gate_failures.append("Candidate equivalence.diffs must be a non-negative integer.")
        elif diffs != 0 and not allow_delta:
            gate_failures.append(
                f"Equivalence gate failed: {diffs} diff(s) against golden snapshot."
            )

    tests = candidate.get("tests")
    if tests is None:
        if require_tests:
            gate_failures.append(
                "Test suite gate failed: missing 'tests' object (pass --skip-tests to opt out)."
            )
    elif not isinstance(tests, dict):
        gate_failures.append("Test suite gate failed: 'tests' must be a JSON object.")
    else:
        failed = tests.get("failed")
        passed = tests.get("passed")
        errors = tests.get("errors", 0)
        if not isinstance(failed, int) or isinstance(failed, bool) or failed < 0:
            gate_failures.append("Test suite gate failed: tests.failed must be a non-negative int.")
        elif failed != 0:
            gate_failures.append(f"Test suite gate failed: {failed} failed test(s).")
        if not isinstance(errors, int) or isinstance(errors, bool) or errors < 0:
            gate_failures.append("Test suite gate failed: tests.errors must be a non-negative int.")
        elif errors != 0:
            gate_failures.append(f"Test suite gate failed: {errors} test error(s).")
        if not isinstance(passed, int) or isinstance(passed, bool) or passed < 1:
            gate_failures.append(
                "Test suite gate failed: tests.passed must be an integer >= 1."
            )

    base_metrics = baseline.get("metrics")
    cand_metrics = candidate.get("metrics")
    if (
        not isinstance(base_metrics, dict)
        or not isinstance(cand_metrics, dict)
        or len(base_metrics) == 0
        or len(cand_metrics) == 0
    ):
        gate_failures.append(
            "Metrics gate failed: both baseline and candidate must provide non-empty 'metrics'."
        )
        base_metrics = base_metrics if isinstance(base_metrics, dict) else {}
        cand_metrics = cand_metrics if isinstance(cand_metrics, dict) else {}

    if max_rss_mb is not None:
        if not _is_finite_number(max_rss_mb) or float(max_rss_mb) <= 0:
            gate_failures.append(
                f"Memory gate failed: --max-rss-mb must be a finite positive number "
                f"(got {max_rss_mb!r})."
            )
        else:
            rss_val = cand_metrics.get("peak_rss_mb")
            if not _is_finite_number(rss_val) or float(rss_val) <= 0:
                gate_failures.append(
                    "Memory gate failed: --max-rss-mb set but candidate metrics.peak_rss_mb "
                    "must be a finite positive number."
                )
            elif float(rss_val) > float(max_rss_mb):
                gate_failures.append(
                    f"Memory gate failed: peak_rss_mb={rss_val} exceeds cap {max_rss_mb} MB."
                )

    rows: list[dict[str, Any]] = []
    all_keys = list(dict.fromkeys([*base_metrics.keys(), *cand_metrics.keys()]))
    comparable_numeric_count = 0
    for key in all_keys:
        in_base = key in base_metrics
        in_cand = key in cand_metrics
        b_val = base_metrics.get(key)
        c_val = cand_metrics.get(key)
        b_valid = in_base and _is_finite_number(b_val)
        c_valid = in_cand and _is_finite_number(c_val)

        if in_base and not b_valid:
            gate_failures.append(
                f"Metrics gate failed: baseline metric '{key}' must be a finite number "
                f"(got {_safe_repr(b_val)})."
            )
        if in_base and not in_cand:
            gate_failures.append(
                f"Metrics gate failed: baseline metric '{key}' is missing from candidate metrics."
            )
        elif in_cand and not c_valid:
            gate_failures.append(
                f"Metrics gate failed: candidate metric '{key}' must be a finite number "
                f"(got {_safe_repr(c_val)})."
            )

        if b_valid and c_valid:
            comparable_numeric_count += 1
            direction = _direction_for(key, overrides)
            rows.append(
                {
                    "metric": key,
                    "before": _format_num(b_val),
                    "after": _format_num(c_val),
                    "delta": _format_delta(float(b_val), float(c_val), direction),
                    "direction": direction,
                }
            )
        else:
            rows.append(
                {
                    "metric": key,
                    "before": "—" if b_val is None else _safe_str(b_val),
                    "after": "—" if c_val is None else _safe_str(c_val),
                    "delta": "—",
                    "direction": "n/a",
                }
            )

    if base_metrics and cand_metrics and comparable_numeric_count == 0:
        gate_failures.append(
            "Metrics gate failed: no comparable finite numeric metrics found between baseline "
            "and candidate."
        )

    ok = len(gate_failures) == 0
    return {
        "ok": ok,
        "gate_failures": gate_failures,
        "baseline_lock": lock_report,
        "equivalence": equiv,
        "tests": tests,
        "ceiling": candidate.get("ceiling") if ok else None,
        "rows": rows,
    }


def _collapse_ws(value: Any) -> str:
    text = _safe_str(value)
    return " ".join(text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ").split("\n"))


def _tsv_cell(value: Any) -> str:
    return _collapse_ws(value)


def _md_cell(value: Any) -> str:
    return _collapse_ws(value).replace("|", "\\|")


def _md_code_cell(value: Any) -> str:
    text = _md_cell(value)
    longest_run = 0
    current = 0
    for ch in text:
        if ch == "`":
            current += 1
            if current > longest_run:
                longest_run = current
        else:
            current = 0
    fence = "`" * (longest_run + 1)
    if text.startswith("`") or text.endswith("`") or (text.startswith(" ") and text.endswith(" ")):
        return f"{fence} {text} {fence}"
    return f"{fence}{text}{fence}"


def _display_delta(delta: str, *, verified: bool) -> str:
    if verified or delta == "—":
        return delta
    return f"{delta} (unverified)"


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    ok = bool(report["ok"])
    verdict = "PASS" if ok else "FAIL"
    lines.append(f"## Delulu Audit Gate: {verdict}")
    lines.append("")
    if not ok:
        lines.append(
            "> **Unverified metrics:** One or more audit gates failed. Before/after values below "
            "are diagnostic only — do not cite deltas from a failed run."
        )
        lines.append("")
    if report["rows"]:
        delta_hdr = "Delta" if ok else "Delta (unverified)"
        lines.append(f"| Metric | Before | After | {delta_hdr} |")
        lines.append("| --- | ---: | ---: | ---: |")
        for row in report["rows"]:
            metric_cell = _md_code_cell(row["metric"])
            before_cell = _md_cell(row["before"])
            after_cell = _md_cell(row["after"])
            delta_cell = _md_cell(_display_delta(row["delta"], verified=ok))
            lines.append(f"| {metric_cell} | {before_cell} | {after_cell} | {delta_cell} |")
        lines.append("")
    if report["baseline_lock"] is not None:
        lock_ok = "PASS" if report["baseline_lock"]["ok"] else "FAIL"
        n_verified = len(report["baseline_lock"].get("verified", []))
        n_checked = report["baseline_lock"]["checked"]
        lines.append(f"- **Baseline lock:** {lock_ok} ({n_verified}/{n_checked} files intact)")
    if isinstance(report.get("equivalence"), dict):
        eq = report["equivalence"]
        checked = eq.get("items_checked", "?")
        checked_str = (
            f"{checked:,}" if isinstance(checked, int) and not isinstance(checked, bool) else _collapse_ws(checked)
        )
        lines.append(
            f"- **Equivalence:** {_collapse_ws(eq.get('diffs'))} diffs across {checked_str} item(s)"
        )
    if isinstance(report.get("tests"), dict):
        t = report["tests"]
        err_part = f", {_collapse_ws(t['errors'])} error(s)" if "errors" in t else ""
        lines.append(
            f"- **Tests:** {_collapse_ws(t.get('passed', 0))} passed, "
            f"{_collapse_ws(t.get('failed', 0))} failed{err_part}"
        )
    if ok and report.get("ceiling"):
        lines.append(f"- **Structural ceiling:** {_collapse_ws(report['ceiling'])}")
    if report["gate_failures"]:
        lines.append("")
        lines.append("### Gate Failures")
        for failure in report["gate_failures"]:
            lines.append(f"- {_collapse_ws(failure)}")
    return "\n".join(lines)


def render_tsv(report: dict[str, Any]) -> str:
    ok = bool(report["ok"])
    verdict = "PASS" if ok else "FAIL"
    delta_hdr = "Delta" if ok else "Delta (unverified)"
    lines = [f"Audit Gate\t{verdict}"]
    if not ok:
        lines.append(
            "Warning\tUnverified metrics — one or more audit gates failed; "
            "do not cite deltas below"
        )
    lines.append(f"Metric\tBefore\tAfter\t{delta_hdr}")
    for row in report["rows"]:
        lines.append(
            "\t".join(
                (
                    _tsv_cell(row["metric"]),
                    _tsv_cell(row["before"]),
                    _tsv_cell(row["after"]),
                    _tsv_cell(_display_delta(row["delta"], verified=ok)),
                )
            )
        )
    if report["baseline_lock"] is not None:
        lock_ok = "PASS" if report["baseline_lock"]["ok"] else "FAIL"
        n_verified = len(report["baseline_lock"].get("verified", []))
        n_checked = report["baseline_lock"]["checked"]
        lines.append(f"Baseline lock\t{lock_ok}\t{n_verified}/{n_checked} files intact")
    if isinstance(report.get("equivalence"), dict):
        eq = report["equivalence"]
        checked = eq.get("items_checked", "?")
        checked_str = (
            f"{checked:,}" if isinstance(checked, int) and not isinstance(checked, bool) else _tsv_cell(checked)
        )
        lines.append(f"Equivalence\t{_tsv_cell(eq.get('diffs'))} diffs\t{checked_str} item(s)")
    if isinstance(report.get("tests"), dict):
        t = report["tests"]
        err_part = f", {_tsv_cell(t['errors'])} error(s)" if "errors" in t else ""
        lines.append(
            f"Tests\t{_tsv_cell(t.get('passed', 0))} passed\t"
            f"{_tsv_cell(t.get('failed', 0))} failed{err_part}"
        )
    for failure in report["gate_failures"]:
        lines.append(f"Gate Failure\t{_tsv_cell(failure)}")
    return "\n".join(lines)


def _parse_directions(items: list[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"Expected metric=higher|lower, got {item!r}")
        name, direction = item.split("=", 1)
        if direction not in ("higher", "lower"):
            raise ValueError(f"Direction must be 'higher' or 'lower', got {direction!r}")
        parsed[name] = direction
    return parsed


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate baseline lock + 0-diff gates and format before/after metrics."
    )
    parser.add_argument("--baseline", required=True, type=Path, help="Baseline metrics JSON.")
    parser.add_argument("--candidate", required=True, type=Path, help="Candidate metrics JSON.")
    parser.add_argument(
        "--lock", type=Path, default=None, help="Path to baseline.lock.json (required unless --no-lock)."
    )
    parser.add_argument(
        "--no-lock",
        action="store_true",
        help="Explicitly skip baseline lock verification (fail-closed by default).",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Allowed root for lock (defaults to the lock manifest's parent directory).",
    )
    parser.add_argument(
        "--allow-delta",
        action="store_true",
        help="Allow non-zero or omitted equivalence diffs (for intentional behavior changes).",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Explicitly allow omitted candidate 'tests' counts.",
    )
    parser.add_argument(
        "--max-rss-mb", type=float, default=None, help="Optional hard cap on candidate peak_rss_mb."
    )
    parser.add_argument(
        "--direction",
        action="append",
        default=[],
        help="Override metric direction as name=higher or name=lower (repeatable).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "tsv", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        directions = _parse_directions(args.direction)
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    report = evaluate_audit(
        baseline,
        candidate,
        lock_path=args.lock,
        root=args.root,
        require_lock=not args.no_lock,
        allow_delta=args.allow_delta,
        require_tests=not args.skip_tests,
        max_rss_mb=args.max_rss_mb,
        directions=directions,
    )
    if args.format == "json":
        try:
            print(json.dumps(_json_safe(report), indent=2, sort_keys=True, allow_nan=False))
        except RecursionError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
    elif args.format == "tsv":
        print(render_tsv(report))
    else:
        print(render_markdown(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
