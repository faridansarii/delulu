"""End-to-end test for the reproducible examples/log-aggregator demo."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEMO_PATH = ROOT / "examples" / "log-aggregator" / "run_demo.py"


def _load_demo_module():
    spec = importlib.util.spec_from_file_location("run_demo", DEMO_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_log_aggregator_demo_passes_with_zero_diffs(capsys: pytest.CaptureFixture[str]) -> None:
    demo = _load_demo_module()
    assert demo.run_demo(events=1000, demo_tamper=False, fmt="markdown") == 0
    out = capsys.readouterr().out
    assert "Delulu Audit Gate: PASS" in out
    assert "Baseline lock:** PASS (2/2 files intact)" in out
    assert "0 diffs across" in out
    assert "Structural ceiling:**" in out


def test_log_aggregator_demo_fails_when_baseline_tampered(
    capsys: pytest.CaptureFixture[str],
) -> None:
    demo = _load_demo_module()
    assert demo.run_demo(events=500, demo_tamper=True, fmt="markdown") == 1
    out = capsys.readouterr().out
    assert "Delulu Audit Gate: FAIL" in out
    assert "Baseline lock:** FAIL (1/2 files intact)" in out
    assert "Equivalence gate failed" in out
    assert "Structural ceiling" not in out


def test_log_aggregator_demo_tamper_handles_small_events_and_bounds_diffs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    demo = _load_demo_module()
    assert demo.run_demo(events=50, demo_tamper=True, fmt="json") == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False
    assert report["baseline_lock"]["ok"] is False
    eq = report["equivalence"]
    assert 0 < eq["diffs"] <= eq["items_checked"]
    assert report["ceiling"] is None


def test_log_aggregator_demo_tsv_reports_pass_and_fail_verdicts(
    capsys: pytest.CaptureFixture[str],
) -> None:
    demo = _load_demo_module()

    assert demo.run_demo(events=200, demo_tamper=False, fmt="tsv") == 0
    pass_tsv = capsys.readouterr().out
    assert pass_tsv.splitlines()[0] == "Audit Gate\tPASS"
    assert "Baseline lock\tPASS\t2/2 files intact" in pass_tsv
    assert "Equivalence\t0 diffs\t" in pass_tsv
    assert "Gate Failure\t" not in pass_tsv

    assert demo.run_demo(events=200, demo_tamper=True, fmt="tsv") == 1
    fail_tsv = capsys.readouterr().out
    assert fail_tsv.splitlines()[0] == "Audit Gate\tFAIL"
    assert fail_tsv.splitlines()[1].startswith("Warning\tUnverified metrics")
    assert "(unverified)" in fail_tsv
    assert "Baseline lock\tFAIL\t1/2 files intact" in fail_tsv
    assert "Gate Failure\tBaseline lock verification failed" in fail_tsv
    assert "Gate Failure\tEquivalence gate failed" in fail_tsv


def test_log_aggregator_demo_single_event_tamper_fails_and_zero_events_rejected(
    capsys: pytest.CaptureFixture[str],
) -> None:
    demo = _load_demo_module()

    assert demo.run_demo(events=1, demo_tamper=True, fmt="json") == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False
    assert report["baseline_lock"]["ok"] is False
    assert report["equivalence"]["diffs"] > 0

    with pytest.raises(ValueError, match=">= 1"):
        demo.run_demo(events=0)

    with pytest.raises(SystemExit) as exc_info:
        demo.main(["--events", "0"])
    assert exc_info.value.code == 2
