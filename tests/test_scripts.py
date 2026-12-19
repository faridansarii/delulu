"""Unit tests for baseline_lock.py and audit_report.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "delulu" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import audit_report
import baseline_lock


def test_lock_and_verify_pass_on_unmodified_files(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    golden = tmp_path / "golden.json"
    manifest = tmp_path / "baseline.lock.json"
    bench.write_text("print('ok')\n", encoding="utf-8")
    golden.write_text('{"items": 100}\n', encoding="utf-8")

    locked = baseline_lock.lock_files(manifest, [bench, golden], root=tmp_path)
    assert len(locked["files"]) == 2

    report = baseline_lock.verify_manifest(manifest, root=tmp_path)
    assert report["ok"] is True
    assert report["checked"] == 2
    assert report["failures"] == []


def test_verify_detects_single_byte_tampering(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    manifest = tmp_path / "baseline.lock.json"
    bench.write_text("x = 1\n", encoding="utf-8")

    baseline_lock.lock_files(manifest, [bench], root=tmp_path)
    bench.write_text("x = 2\n", encoding="utf-8")

    report = baseline_lock.verify_manifest(manifest, root=tmp_path)
    assert report["ok"] is False
    assert report["failures"][0]["status"] == "TAMPERED"


def test_verify_detects_deleted_baseline_file(tmp_path: Path) -> None:
    golden = tmp_path / "golden.json"
    manifest = tmp_path / "baseline.lock.json"
    golden.write_text("{}", encoding="utf-8")

    baseline_lock.lock_files(manifest, [golden], root=tmp_path)
    golden.unlink()

    report = baseline_lock.verify_manifest(manifest, root=tmp_path)
    assert report["ok"] is False
    assert report["failures"][0]["status"] == "MISSING"


def test_verify_detects_direct_manifest_tampering(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    manifest = tmp_path / "baseline.lock.json"
    bench.write_text("x = 1\n", encoding="utf-8")
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)

    # Attacker edits both bench.py and the hash inside manifest without recomputing manifest_sha256.
    bench.write_text("x = 999\n", encoding="utf-8")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["files"][0]["sha256"] = "0" * 64
    manifest.write_text(json.dumps(data), encoding="utf-8")

    report = baseline_lock.verify_manifest(manifest, root=tmp_path)
    assert report["ok"] is False
    assert report["failures"][0]["status"] == "TAMPERED_MANIFEST"


def test_lock_refuses_silent_overwrite_without_force(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    manifest = tmp_path / "baseline.lock.json"
    bench.write_text("v1\n", encoding="utf-8")
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)

    with pytest.raises(baseline_lock.BaselineLockError, match="--force"):
        baseline_lock.lock_files(manifest, [bench], root=tmp_path, force=False)

    baseline_lock.lock_files(manifest, [bench], root=tmp_path, force=True)


def test_lock_blocks_path_traversal_and_symlink_escape(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    escape_link = workspace / "link.txt"
    escape_link.symlink_to(outside)

    with pytest.raises(baseline_lock.BaselineLockError, match="outside root"):
        baseline_lock.lock_files(workspace / "baseline.lock.json", [outside], root=workspace)

    with pytest.raises(baseline_lock.BaselineLockError, match="outside root"):
        baseline_lock.lock_files(workspace / "baseline.lock.json", [escape_link], root=workspace)


def test_lock_enforces_max_bytes_cap(tmp_path: Path) -> None:
    big = tmp_path / "big.bin"
    big.write_bytes(b"a" * 100)
    with pytest.raises(baseline_lock.BaselineLockError, match="size cap"):
        baseline_lock.lock_files(tmp_path / "lock.json", [big], root=tmp_path, max_bytes=50)


def test_audit_report_passes_and_computes_speedups(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    bench.write_text("pass\n", encoding="utf-8")
    manifest = tmp_path / "baseline.lock.json"
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)

    baseline = {
        "metrics": {
            "cold_wall_s": 50.0,
            "throughput_per_sec": 20.0,
            "peak_rss_mb": 900.0,
            "sql_queries": 200,
        }
    }
    candidate = {
        "metrics": {
            "cold_wall_s": 2.0,
            "throughput_per_sec": 500.0,
            "peak_rss_mb": 300.0,
            "sql_queries": 10,
        },
        "equivalence": {"diffs": 0, "items_checked": 1000},
        "tests": {"passed": 42, "failed": 0},
        "ceiling": "Remaining wall time is dominated by upstream network RTT.",
    }

    report = audit_report.evaluate_audit(
        baseline, candidate, lock_path=manifest, root=tmp_path, max_rss_mb=1024.0
    )
    assert report["ok"] is True
    by_metric = {row["metric"]: row for row in report["rows"]}
    assert by_metric["cold_wall_s"]["delta"] == "25.0x lower"
    assert by_metric["throughput_per_sec"]["delta"] == "25.0x higher"
    assert by_metric["sql_queries"]["delta"] == "20.0x lower"

    md = audit_report.render_markdown(report)
    assert "Delulu Audit Gate: PASS" in md
    assert "0 diffs across 1,000 item(s)" in md

    tsv = audit_report.render_tsv(report)
    assert "cold_wall_s\t50.00\t2.000\t25.0x lower" in tsv


def test_audit_report_fails_on_diffs_tamper_tests_or_rss(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    bench.write_text("v1\n", encoding="utf-8")
    manifest = tmp_path / "baseline.lock.json"
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)
    bench.write_text("v2\n", encoding="utf-8")  # tamper!

    baseline = {"metrics": {"wall_s": 10.0, "peak_rss_mb": 500.0}}
    candidate = {
        "metrics": {"wall_s": 1.0, "peak_rss_mb": 2048.0},
        "equivalence": {"diffs": 3, "items_checked": 100},
        "tests": {"passed": 10, "failed": 2},
    }

    report = audit_report.evaluate_audit(
        baseline, candidate, lock_path=manifest, root=tmp_path, max_rss_mb=1024.0
    )
    assert report["ok"] is False
    assert len(report["gate_failures"]) == 4


def test_audit_report_fails_closed_on_missing_or_malformed_gates(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    bench.write_text("v1\n", encoding="utf-8")
    manifest = tmp_path / "baseline.lock.json"
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)

    baseline = {"metrics": {"wall_s": 10.0}}

    # Missing --lock, equivalence, tests, and peak_rss_mb (when max_rss_mb is set) must all fail.
    missing_report = audit_report.evaluate_audit(
        baseline, {"metrics": {"wall_s": 1.0}}, max_rss_mb=512.0
    )
    assert missing_report["ok"] is False
    assert len(missing_report["gate_failures"]) == 4

    # Malformed shapes must fail closed rather than silently skipping checks.
    malformed_report = audit_report.evaluate_audit(
        baseline,
        {
            "metrics": {"wall_s": 1.0, "peak_rss_mb": "N/A"},
            "equivalence": "ok",
            "tests": {"passed": 0},
        },
        lock_path=manifest,
        root=tmp_path,
        max_rss_mb=512.0,
    )
    assert malformed_report["ok"] is False
    assert len(malformed_report["gate_failures"]) >= 4

    # Explicit opt-outs (--no-lock / --allow-delta / --skip-tests) still work when intended.
    opted_out = audit_report.evaluate_audit(
        baseline,
        {"metrics": {"wall_s": 1.0}},
        require_lock=False,
        allow_delta=True,
        require_tests=False,
    )
    assert opted_out["ok"] is True


def test_audit_report_rejects_nan_negative_and_nonfinite_rss_and_limits(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    bench.write_text("v1\n", encoding="utf-8")
    manifest = tmp_path / "baseline.lock.json"
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)

    baseline = {"metrics": {"wall_s": 10.0, "peak_rss_mb": 200.0}}

    for bad_rss in (float("nan"), float("-inf"), float("inf"), -50.0, 0.0):
        candidate = {
            "metrics": {"wall_s": 1.0, "peak_rss_mb": bad_rss},
            "equivalence": {"diffs": 0, "items_checked": 10},
            "tests": {"passed": 5, "failed": 0},
        }
        report = audit_report.evaluate_audit(
            baseline, candidate, lock_path=manifest, root=tmp_path, max_rss_mb=512.0
        )
        assert report["ok"] is False, f"Expected RSS={bad_rss!r} to fail"
        assert any("Memory gate failed" in msg for msg in report["gate_failures"])

    valid_candidate = {
        "metrics": {"wall_s": 1.0, "peak_rss_mb": 128.0},
        "equivalence": {"diffs": 0, "items_checked": 10},
        "tests": {"passed": 5, "failed": 0},
    }
    for bad_limit in (float("nan"), float("inf"), float("-inf"), -10.0, 0.0):
        report = audit_report.evaluate_audit(
            baseline, valid_candidate, lock_path=manifest, root=tmp_path, max_rss_mb=bad_limit
        )
        assert report["ok"] is False, f"Expected max_rss_mb={bad_limit!r} to fail"
        assert any("Memory gate failed" in msg for msg in report["gate_failures"])


def test_audit_report_rejects_test_errors_empty_metrics_and_hides_ceiling_on_fail(
    tmp_path: Path,
) -> None:
    bench = tmp_path / "bench.py"
    bench.write_text("v1\n", encoding="utf-8")
    manifest = tmp_path / "baseline.lock.json"
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)

    baseline = {"metrics": {"wall_s": 10.0}}

    # 0 failed but 4 collection/fixture errors must fail and hide ceiling.
    err_candidate = {
        "metrics": {"wall_s": 1.0},
        "equivalence": {"diffs": 0, "items_checked": 10},
        "tests": {"passed": 10, "failed": 0, "errors": 4},
        "ceiling": "Should be withheld on failure.",
    }
    err_report = audit_report.evaluate_audit(
        baseline, err_candidate, lock_path=manifest, root=tmp_path
    )
    assert err_report["ok"] is False
    assert any("4 test error(s)" in msg for msg in err_report["gate_failures"])
    assert err_report["ceiling"] is None
    err_md = audit_report.render_markdown(err_report)
    assert "4 error(s)" in err_md
    assert "Structural ceiling" not in err_md

    # Empty metrics dicts must fail closed.
    empty_metrics_report = audit_report.evaluate_audit(
        {"metrics": {}},
        {
            "metrics": {},
            "equivalence": {"diffs": 0, "items_checked": 10},
            "tests": {"passed": 5, "failed": 0},
        },
        lock_path=manifest,
        root=tmp_path,
    )
    assert empty_metrics_report["ok"] is False
    assert any("non-empty 'metrics'" in msg for msg in empty_metrics_report["gate_failures"])

    # Non-finite metric value must fail closed.
    nan_metric_report = audit_report.evaluate_audit(
        baseline,
        {
            "metrics": {"wall_s": float("nan")},
            "equivalence": {"diffs": 0, "items_checked": 10},
            "tests": {"passed": 5, "failed": 0},
        },
        lock_path=manifest,
        root=tmp_path,
    )
    assert nan_metric_report["ok"] is False
    assert any("must be a finite number" in msg for msg in nan_metric_report["gate_failures"])


def test_audit_report_enforces_baseline_metric_retention_contract(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    bench.write_text("v1\n", encoding="utf-8")
    manifest = tmp_path / "baseline.lock.json"
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)

    baseline = {"metrics": {"wall_s": 10.0, "peak_rss_mb": 200.0, "sql_queries": 50}}

    # Dropping peak_rss_mb (even when --max-rss-mb is NOT set) must fail closed.
    dropped_rss = audit_report.evaluate_audit(
        baseline,
        {
            "metrics": {"wall_s": 1.0, "sql_queries": 5},
            "equivalence": {"diffs": 0, "items_checked": 10},
            "tests": {"passed": 5, "failed": 0},
        },
        lock_path=manifest,
        root=tmp_path,
    )
    assert dropped_rss["ok"] is False
    assert any("peak_rss_mb" in msg and "missing" in msg for msg in dropped_rss["gate_failures"])

    # Replacing a regressed baseline metric with "skipped" or None must fail closed.
    replaced = audit_report.evaluate_audit(
        baseline,
        {
            "metrics": {"wall_s": 1.0, "peak_rss_mb": "skipped", "sql_queries": None},
            "equivalence": {"diffs": 0, "items_checked": 10},
            "tests": {"passed": 5, "failed": 0},
        },
        lock_path=manifest,
        root=tmp_path,
    )
    assert replaced["ok"] is False
    assert any("peak_rss_mb" in msg for msg in replaced["gate_failures"])
    assert any("sql_queries" in msg for msg in replaced["gate_failures"])

    # Retaining all baseline metrics + adding an extra finite candidate-only metric passes.
    with_extra = audit_report.evaluate_audit(
        baseline,
        {
            "metrics": {
                "wall_s": 1.0,
                "peak_rss_mb": 180.0,
                "sql_queries": 5,
                "cache_hit_rate": 0.95,
            },
            "equivalence": {"diffs": 0, "items_checked": 10},
            "tests": {"passed": 5, "failed": 0},
        },
        lock_path=manifest,
        root=tmp_path,
    )
    assert with_extra["ok"] is True


def test_malformed_manifests_and_inputs_fail_closed_without_crashing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()

    # Invalid UTF-8 manifest must return CORRUPT_MANIFEST rather than raising UnicodeDecodeError.
    bad_utf8 = workspace / "bad_utf8.lock.json"
    bad_utf8.write_bytes(b"\xff\xfe\x00")
    utf8_report = baseline_lock.verify_manifest(bad_utf8, root=workspace)
    assert utf8_report["ok"] is False
    assert utf8_report["failures"][0]["status"] == "CORRUPT_MANIFEST"

    # Non-dict entries and empty files list must not raise AttributeError.
    for payload in (
        {"schema_version": 1, "files": ["not-a-dict"], "manifest_sha256": "x"},
        {"schema_version": 1, "files": [], "manifest_sha256": "x"},
    ):
        m = workspace / "bad_files.lock.json"
        m.write_text(json.dumps(payload), encoding="utf-8")
        r = baseline_lock.verify_manifest(m, root=workspace)
        assert r["ok"] is False
        assert r["failures"][0]["status"] == "CORRUPT_MANIFEST"

    # Malformed size_bytes with recomputed manifest_sha256 must fail as CORRUPT_ENTRY.
    bad_entry_files = [{"path": "a.py", "sha256": "0" * 64, "size_bytes": "10"}]
    bad_entry = workspace / "bad_entry.lock.json"
    bad_entry.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": bad_entry_files,
                "manifest_sha256": baseline_lock._manifest_checksum(bad_entry_files),
            }
        ),
        encoding="utf-8",
    )
    entry_report = baseline_lock.verify_manifest(bad_entry, root=workspace)
    assert entry_report["ok"] is False
    assert entry_report["failures"][0]["status"] == "CORRUPT_ENTRY"

    # Non-positive max_bytes fails with BaselineLockError.
    target = workspace / "bench.py"
    target.write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(baseline_lock.BaselineLockError, match="positive integer"):
        baseline_lock.lock_files(workspace / "ok.lock.json", [target], root=workspace, max_bytes=0)

    # Lock outside root passed into evaluate_audit must fail closed cleanly (not crash).
    outside_lock = tmp_path / "outside.lock.json"
    outside_lock.write_text("{}", encoding="utf-8")
    escaped_report = audit_report.evaluate_audit(
        {"metrics": {"wall_s": 2.0}},
        {
            "metrics": {"wall_s": 1.0},
            "equivalence": {"diffs": 0, "items_checked": 1},
            "tests": {"passed": 1, "failed": 0},
        },
        lock_path=outside_lock,
        root=workspace,
    )
    assert escaped_report["ok"] is False
    assert escaped_report["baseline_lock"]["failures"][0]["status"] == "LOCK_ERROR"

    # Non-dict JSON payloads fail closed without AttributeError.
    non_dict = audit_report.evaluate_audit([], "bad", require_lock=False)  # type: ignore[arg-type]
    assert non_dict["ok"] is False

    # CLI --format json with NaN metric & --max-rss-mb nan exits 1 and emits valid strict JSON.
    base_json = workspace / "base.json"
    cand_json = workspace / "cand.json"
    base_json.write_text('{"metrics": {"wall_s": 10.0, "peak_rss_mb": 100.0}}', encoding="utf-8")
    cand_json.write_text(
        '{"metrics": {"wall_s": 1.0, "peak_rss_mb": NaN}, '
        '"equivalence": {"diffs": 0, "items_checked": 1}, '
        '"tests": {"passed": 1, "failed": 0}}',
        encoding="utf-8",
    )
    rc = audit_report.main(
        [
            "--baseline",
            str(base_json),
            "--candidate",
            str(cand_json),
            "--no-lock",
            "--max-rss-mb",
            "nan",
            "--format",
            "json",
        ]
    )
    assert rc == 1
    out = capsys.readouterr().out
    parsed = json.loads(
        out,
        parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Invalid JSON constant {c}")),
    )
    assert parsed["ok"] is False
    assert parsed["ceiling"] is None


def test_audit_report_tsv_pass_fail_and_cli_flags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bench = tmp_path / "bench.py"
    bench.write_text("v1\n", encoding="utf-8")
    manifest = tmp_path / "baseline.lock.json"
    baseline_lock.lock_files(manifest, [bench], root=tmp_path)

    base_json = tmp_path / "base.json"
    cand_json = tmp_path / "cand.json"
    base_json.write_text(
        json.dumps({"metrics": {"custom_metric": 10.0, "peak_rss_mb": 200.0}}), encoding="utf-8"
    )
    cand_json.write_text(
        json.dumps(
            {
                "metrics": {"custom_metric": 40.0, "peak_rss_mb": 200.0},
                "equivalence": {"diffs": 0, "items_checked": 5},
                "tests": {"passed": 2, "failed": 0, "errors": 0},
            }
        ),
        encoding="utf-8",
    )

    # Exact peak_rss_mb == max_rss_mb boundary passes; --direction overrides delta label.
    rc = audit_report.main(
        [
            "--lock",
            str(manifest),
            "--baseline",
            str(base_json),
            "--candidate",
            str(cand_json),
            "--max-rss-mb",
            "200.0",
            "--direction",
            "custom_metric=higher",
            "--format",
            "tsv",
        ]
    )
    assert rc == 0
    pass_tsv = capsys.readouterr().out
    assert pass_tsv.splitlines()[0] == "Audit Gate\tPASS"
    assert "custom_metric\t10.00\t40.00\t4.0x higher" in pass_tsv
    assert "Baseline lock\tPASS\t1/1 files intact" in pass_tsv
    assert "Gate Failure\t" not in pass_tsv

    # Failing TSV must emit FAIL verdict and every Gate Failure line.
    bench.write_text("tampered\n", encoding="utf-8")
    rc_fail = audit_report.main(
        [
            "--lock",
            str(manifest),
            "--baseline",
            str(base_json),
            "--candidate",
            str(cand_json),
            "--max-rss-mb",
            "199.9",
            "--format",
            "tsv",
        ]
    )
    assert rc_fail == 1
    fail_tsv = capsys.readouterr().out
    assert fail_tsv.splitlines()[0] == "Audit Gate\tFAIL"
    assert "Baseline lock\tFAIL\t0/1 files intact" in fail_tsv
    assert "Gate Failure\tBaseline lock verification failed" in fail_tsv
    assert "Gate Failure\tMemory gate failed" in fail_tsv

    # Invalid --direction returns exit code 2 cleanly; explicit opt-out CLI flags work.
    assert (
        audit_report.main(
            [
                "--baseline",
                str(base_json),
                "--candidate",
                str(cand_json),
                "--direction",
                "badformat",
            ]
        )
        == 2
    )
    assert (
        audit_report.main(
            [
                "--baseline",
                str(base_json),
                "--candidate",
                str(cand_json),
                "--direction",
                "custom_metric=sideways",
            ]
        )
        == 2
    )
    minimal_cand = tmp_path / "min_cand.json"
    minimal_cand.write_text(
        json.dumps({"metrics": {"custom_metric": 12.0, "peak_rss_mb": 150.0}}), encoding="utf-8"
    )
    assert (
        audit_report.main(
            [
                "--baseline",
                str(base_json),
                "--candidate",
                str(minimal_cand),
                "--no-lock",
                "--allow-delta",
                "--skip-tests",
            ]
        )
        == 0
    )


def test_audit_report_handles_401_digit_int_deep_json_booleans_and_extreme_deltas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    huge = 10**400  # 401-digit integer overflows float()
    base_json = tmp_path / "base_huge.json"
    cand_json = tmp_path / "cand_huge.json"
    base_json.write_text(json.dumps({"metrics": {"wall_s": 10.0}}), encoding="utf-8")
    cand_json.write_text(
        json.dumps(
            {
                "metrics": {"wall_s": huge},
                "equivalence": {"diffs": 0, "items_checked": 1},
                "tests": {"passed": 1, "failed": 0},
            }
        ),
        encoding="utf-8",
    )
    assert (
        audit_report.main(
            [
                "--baseline",
                str(base_json),
                "--candidate",
                str(cand_json),
                "--no-lock",
                "--format",
                "json",
            ]
        )
        == 1
    )
    huge_out = json.loads(capsys.readouterr().out)
    assert huge_out["ok"] is False
    assert any("must be a finite number" in msg for msg in huge_out["gate_failures"])

    # Deeply nested JSON (> C and Python limits) returns exit code 2 without RecursionError.
    deep_json = tmp_path / "deep.json"
    deep_json.write_text("[" * 20000 + "]" * 20000, encoding="utf-8")
    assert (
        audit_report.main(
            ["--baseline", str(deep_json), "--candidate", str(cand_json), "--no-lock"]
        )
        == 2
    )
    capsys.readouterr()

    # Depth 250 parses on all Python 3.10-3.13 runtimes and exercises _json_safe's 200-level cap.
    depth_250_cand = tmp_path / "depth_250_cand.json"
    depth_250_cand.write_text(
        '{"metrics": {"wall_s": 1.0}, "equivalence": {"diffs": 0, "items_checked": 1, "extra": '
        + ("[" * 250)
        + "1"
        + ("]" * 250)
        + '}, "tests": {"passed": 1, "failed": 0}}',
        encoding="utf-8",
    )
    assert (
        audit_report.main(
            [
                "--baseline",
                str(base_json),
                "--candidate",
                str(depth_250_cand),
                "--no-lock",
                "--format",
                "json",
            ]
        )
        == 0
    )
    depth_250_raw = capsys.readouterr().out
    assert "<nested depth limit exceeded>" in depth_250_raw
    assert json.loads(depth_250_raw)["ok"] is True

    # Depth 1500 is rejected at parse time on Python 3.10-3.11 (exit 2) and capped on 3.12+ (exit 0).
    nested_cand = tmp_path / "nested_cand.json"
    nested_cand.write_text(
        '{"metrics": {"wall_s": 1.0}, "equivalence": {"diffs": 0, "items_checked": 1, "extra": '
        + ("[" * 1500)
        + "1"
        + ("]" * 1500)
        + '}, "tests": {"passed": 1, "failed": 0}}',
        encoding="utf-8",
    )
    rc_1500 = audit_report.main(
        [
            "--baseline",
            str(base_json),
            "--candidate",
            str(nested_cand),
            "--no-lock",
            "--format",
            "json",
        ]
    )
    captured_1500 = capsys.readouterr()
    assert rc_1500 in (0, 2)
    if rc_1500 == 0:
        assert "<nested depth limit exceeded>" in captured_1500.out
        assert json.loads(captured_1500.out)["ok"] is True
    else:
        assert "ERROR:" in captured_1500.err


def test_audit_report_escapes_markdown_tsv_cells_and_marks_failed_deltas_unverified() -> None:
    # Passing report with hostile characters in metric names and ceiling must keep tables intact.
    tricky_name = "lat|p99\t`bad`\nAudit Gate\tFAIL"
    pass_report = audit_report.evaluate_audit(
        {"metrics": {tricky_name: 10.0}},
        {
            "metrics": {tricky_name: 2.0},
            "equivalence": {"diffs": 0, "items_checked": 5},
            "tests": {"passed": 3, "failed": 0},
            "ceiling": "Line 1\nLine 2\twith tab",
        },
        require_lock=False,
    )
    assert pass_report["ok"] is True

    md_pass = audit_report.render_markdown(pass_report)
    assert "Unverified metrics" not in md_pass
    assert "(unverified)" not in md_pass
    metric_md_lines = [line for line in md_pass.splitlines() if "lat\\|p99" in line]
    assert len(metric_md_lines) == 1
    assert "``lat\\|p99 `bad` Audit Gate FAIL``" in metric_md_lines[0]
    assert "- **Structural ceiling:** Line 1 Line 2 with tab" in md_pass

    tsv_pass = audit_report.render_tsv(pass_report)
    tsv_pass_lines = tsv_pass.splitlines()
    assert tsv_pass_lines[0] == "Audit Gate\tPASS"
    assert not any(line == "Audit Gate\tFAIL" for line in tsv_pass_lines)
    metric_tsv_row = tsv_pass_lines[2]
    assert len(metric_tsv_row.split("\t")) == 4
    assert metric_tsv_row.startswith("lat|p99 `bad` Audit Gate FAIL\t10.00\t2.000\t5.0x lower")

    # Failed report must warn clearly and tag deltas as (unverified) in both Markdown and TSV.
    fail_report = audit_report.evaluate_audit(
        {"metrics": {"wall_time_s": 2.0}},
        {
            "metrics": {"wall_time_s": 0.001},
            "equivalence": {"diffs": 99, "items_checked": 100},
            "tests": {"passed": 1, "failed": 0},
        },
        require_lock=False,
    )
    assert fail_report["ok"] is False

    md_fail = audit_report.render_markdown(fail_report)
    assert "Unverified metrics" in md_fail
    assert "| Metric | Before | After | Delta (unverified) |" in md_fail
    assert "2000.0x lower (unverified)" in md_fail

    tsv_fail = audit_report.render_tsv(fail_report)
    tsv_fail_lines = tsv_fail.splitlines()
    assert tsv_fail_lines[0] == "Audit Gate\tFAIL"
    assert tsv_fail_lines[1].startswith("Warning\tUnverified metrics")
    assert "Metric\tBefore\tAfter\tDelta (unverified)" in tsv_fail
    assert "wall_time_s\t2.000\t0.001\t2000.0x lower (unverified)" in tsv_fail

    # Extreme float deltas must never render inf / +inf% / -inf%.
    for before, after, direction in (
        (1e-300, 1e200, "lower"),
        (1e-300, -1e200, "lower"),
        (1e308, 1e-300, "lower"),
        (1e-300, 1e308, "higher"),
        (1e-300, -1e200, "higher"),
    ):
        delta = audit_report._format_delta(before, after, direction)
        assert "inf" not in delta.lower(), f"Non-finite delta rendered: {delta!r}"

    # Boolean values must not spoof int fields (True == 1, False == 0 in Python).
    bool_report = audit_report.evaluate_audit(
        {"metrics": {"wall_s": 10.0}},
        {
            "metrics": {"wall_s": True},
            "equivalence": {"diffs": False, "items_checked": 1},
            "tests": {"passed": True, "failed": False, "errors": False},
        },
        require_lock=False,
    )
    assert bool_report["ok"] is False
    assert len(bool_report["gate_failures"]) >= 5


def test_baseline_lock_rejects_bool_schema_version_nul_path_deep_json_and_edge_cases(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    sample = workspace / "bench.py"
    sample.write_text("x = 1\n", encoding="utf-8")

    # Missing manifest returns MISSING_MANIFEST with verified=[].
    missing = baseline_lock.verify_manifest(workspace / "does_not_exist.json", root=workspace)
    assert missing["ok"] is False
    assert missing["verified"] == []
    assert missing["failures"][0]["status"] == "MISSING_MANIFEST"

    # Empty targets and locking manifest inside itself both raise BaselineLockError.
    with pytest.raises(baseline_lock.BaselineLockError, match="at least one"):
        baseline_lock.lock_files(workspace / "empty.lock.json", [], root=workspace)
    self_manifest = workspace / "self.lock.json"
    self_manifest.write_text("{}", encoding="utf-8")
    with pytest.raises(baseline_lock.BaselineLockError, match="inside itself"):
        baseline_lock.lock_files(self_manifest, [self_manifest], root=workspace, force=True)

    # schema_version: true must NOT match integer SCHEMA_VERSION == 1.
    files_entry = [{"path": "bench.py", "sha256": "0" * 64, "size_bytes": 6}]
    bool_ver = workspace / "bool_ver.lock.json"
    bool_ver.write_text(
        json.dumps(
            {
                "schema_version": True,
                "files": files_entry,
                "manifest_sha256": baseline_lock._manifest_checksum(files_entry),
            }
        ),
        encoding="utf-8",
    )
    bool_ver_report = baseline_lock.verify_manifest(bool_ver, root=workspace)
    assert bool_ver_report["ok"] is False
    assert bool_ver_report["failures"][0]["status"] == "CORRUPT_MANIFEST"

    # Forged NUL byte path must fail cleanly as CORRUPT_ENTRY (no ValueError traceback).
    nul_entries = [{"path": "a\x00b", "sha256": "0" * 64, "size_bytes": 1}]
    nul_manifest = workspace / "nul.lock.json"
    nul_manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": nul_entries,
                "manifest_sha256": baseline_lock._manifest_checksum(nul_entries),
            }
        ),
        encoding="utf-8",
    )
    nul_report = baseline_lock.verify_manifest(nul_manifest, root=workspace)
    assert nul_report["ok"] is False
    assert nul_report["failures"][0]["status"] == "CORRUPT_ENTRY"
    with pytest.raises(baseline_lock.BaselineLockError, match="NUL"):
        baseline_lock.lock_files(workspace / "nul2.lock.json", [Path("a\x00b")], root=workspace)

    # Boolean and negative size_bytes fail as CORRUPT_ENTRY.
    for bad_size in (False, -1):
        bad_sz_entries = [{"path": "bench.py", "sha256": "0" * 64, "size_bytes": bad_size}]
        m = workspace / "bad_sz.lock.json"
        m.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "files": bad_sz_entries,
                    "manifest_sha256": baseline_lock._manifest_checksum(bad_sz_entries),
                }
            ),
            encoding="utf-8",
        )
        rep = baseline_lock.verify_manifest(m, root=workspace)
        assert rep["ok"] is False
        assert rep["failures"][0]["status"] == "CORRUPT_ENTRY"

    # Deeply nested manifest JSON returns CORRUPT_MANIFEST without RecursionError.
    deep_manifest = workspace / "deep.lock.json"
    deep_manifest.write_text("[" * 20000 + "]" * 20000, encoding="utf-8")
    deep_report = baseline_lock.verify_manifest(deep_manifest, root=workspace)
    assert deep_report["ok"] is False
    assert deep_report["failures"][0]["status"] == "CORRUPT_MANIFEST"


def test_cli_entrypoints_return_expected_exit_codes(tmp_path: Path) -> None:
    bench = tmp_path / "bench.py"
    bench.write_text("print(1)\n", encoding="utf-8")
    manifest = tmp_path / "baseline.lock.json"
    base_json = tmp_path / "base.json"
    cand_json = tmp_path / "cand.json"
    base_json.write_text(json.dumps({"metrics": {"wall_s": 20.0}}), encoding="utf-8")
    cand_json.write_text(
        json.dumps(
            {
                "metrics": {"wall_s": 2.0},
                "equivalence": {"diffs": 0, "items_checked": 10},
                "tests": {"passed": 3, "failed": 0},
            }
        ),
        encoding="utf-8",
    )

    # Works out-of-the-box without --root (defaults safely to manifest.parent).
    assert baseline_lock.main(["lock", "--manifest", str(manifest), str(bench)]) == 0
    assert baseline_lock.main(["verify", "--manifest", str(manifest)]) == 0
    # Missing --lock fails closed by default.
    assert (
        audit_report.main(["--baseline", str(base_json), "--candidate", str(cand_json)]) == 1
    )
    assert (
        audit_report.main(
            [
                "--baseline",
                str(base_json),
                "--candidate",
                str(cand_json),
                "--lock",
                str(manifest),
                "--format",
                "markdown",
            ]
        )
        == 0
    )

    bench.write_text("print(2)\n", encoding="utf-8")
    assert baseline_lock.main(["verify", "--manifest", str(manifest), "--root", str(tmp_path)]) == 1
    assert (
        audit_report.main(
            [
                "--baseline",
                str(base_json),
                "--candidate",
                str(cand_json),
                "--lock",
                str(manifest),
                "--root",
                str(tmp_path),
            ]
        )
        == 1
    )
