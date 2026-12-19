#!/usr/bin/env python3
"""SHA-256 baseline drift checker for the Delulu engineering harness.

Records SHA-256 hashes of benchmark harnesses, reproducer scripts, and golden output snapshots
BEFORE source edits and checks for local drift before reporting results. This is a cooperative
local integrity check (not adversarial protection against an agent with workspace write access;
review the lock hash or verify in CI against the unmodified base commit for untrusted runs).

Zero external dependencies. No network calls. Local filesystem only.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
CHUNK_BYTES = 1024 * 1024  # 1 MiB streaming reads
DEFAULT_MAX_FILE_BYTES = 512 * 1024 * 1024  # 512 MiB cap


class BaselineLockError(Exception):
    """Raised when a path escapes the root or violates lock constraints."""


def _resolve_within_root(path: Path, root: Path) -> tuple[Path, str]:
    """Resolve `path` and enforce containment inside `root` at resolution time."""
    if "\x00" in str(path) or "\x00" in str(root):
        raise BaselineLockError("Refusing path containing NUL byte.")
    try:
        resolved_root = root.resolve()
        candidate = (resolved_root / path).resolve() if not path.is_absolute() else path.resolve()
    except (OSError, ValueError) as exc:
        raise BaselineLockError(f"Refusing invalid path: {path}") from exc
    try:
        rel = candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise BaselineLockError(
            f"Refusing path outside root ({resolved_root}): {path} -> {candidate}"
        ) from exc
    return candidate, rel.as_posix()


def _hash_file(path: Path, max_bytes: int) -> tuple[str, int]:
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes <= 0:
        raise BaselineLockError(f"max_bytes must be a positive integer (got {max_bytes!r}).")
    if not path.is_file():
        raise BaselineLockError(f"Not a regular file: {path}")
    try:
        size = path.stat().st_size
        if size > max_bytes:
            raise BaselineLockError(f"File exceeds size cap ({size} > {max_bytes} bytes): {path}")
        digest = hashlib.sha256()
        read_total = 0
        with path.open("rb") as handle:
            while chunk := handle.read(CHUNK_BYTES):
                read_total += len(chunk)
                if read_total > max_bytes:
                    raise BaselineLockError(f"File grew past size cap during read: {path}")
                digest.update(chunk)
    except OSError as exc:
        raise BaselineLockError(f"Cannot read {path}: {exc}") from exc
    return digest.hexdigest(), read_total


def _manifest_checksum(files: list[dict[str, Any]]) -> str:
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _write_json_atomically(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".baseline-lock-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def lock_files(
    manifest_path: Path,
    targets: list[Path],
    *,
    root: Path,
    force: bool = False,
    max_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> dict[str, Any]:
    if not targets:
        raise BaselineLockError("Provide at least one baseline file to lock.")
    resolved_manifest, _ = _resolve_within_root(manifest_path, root)
    if resolved_manifest.exists() and not force:
        raise BaselineLockError(
            f"Manifest already exists at {resolved_manifest}. Pass --force only after "
            "disclosing a baseline reset and re-measuring on the unmodified base branch."
        )

    seen: set[str] = set()
    entries: list[dict[str, Any]] = []
    for target in targets:
        resolved_target, rel_posix = _resolve_within_root(target, root)
        if resolved_target == resolved_manifest:
            raise BaselineLockError("Cannot lock the manifest file inside itself.")
        if rel_posix in seen:
            continue
        seen.add(rel_posix)
        sha256, size_bytes = _hash_file(resolved_target, max_bytes=max_bytes)
        entries.append({"path": rel_posix, "sha256": sha256, "size_bytes": size_bytes})

    entries.sort(key=lambda item: item["path"])
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "created_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "files": entries,
        "manifest_sha256": _manifest_checksum(entries),
    }
    _write_json_atomically(resolved_manifest, manifest)
    return manifest


def verify_manifest(
    manifest_path: Path,
    *,
    root: Path,
    max_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> dict[str, Any]:
    resolved_manifest, _ = _resolve_within_root(manifest_path, root)
    if not resolved_manifest.is_file():
        return {
            "ok": False,
            "error": f"Manifest not found: {resolved_manifest}",
            "checked": 0,
            "verified": [],
            "failures": [{"path": str(manifest_path), "status": "MISSING_MANIFEST"}],
        }

    try:
        raw = json.loads(resolved_manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        return {
            "ok": False,
            "error": f"Invalid manifest JSON: {exc}",
            "checked": 0,
            "verified": [],
            "failures": [{"path": str(manifest_path), "status": "CORRUPT_MANIFEST"}],
        }

    schema_version = raw.get("schema_version") if isinstance(raw, dict) else None
    if (
        not isinstance(raw, dict)
        or isinstance(schema_version, bool)
        or schema_version != SCHEMA_VERSION
        or not isinstance(raw.get("files"), list)
        or len(raw["files"]) == 0
        or any(not isinstance(item, dict) for item in raw["files"])
    ):
        return {
            "ok": False,
            "error": "Unsupported or malformed baseline lock manifest.",
            "checked": 0,
            "verified": [],
            "failures": [{"path": str(manifest_path), "status": "CORRUPT_MANIFEST"}],
        }

    files: list[dict[str, Any]] = raw["files"]
    expected_manifest_sha = raw.get("manifest_sha256")
    actual_manifest_sha = _manifest_checksum(files)
    if not isinstance(expected_manifest_sha, str) or expected_manifest_sha != actual_manifest_sha:
        return {
            "ok": False,
            "error": "Manifest self-checksum mismatch (manifest was edited directly).",
            "checked": 0,
            "verified": [],
            "failures": [{"path": str(manifest_path), "status": "TAMPERED_MANIFEST"}],
        }

    failures: list[dict[str, Any]] = []
    verified: list[dict[str, Any]] = []
    for entry in files:
        rel_path = entry.get("path")
        expected_sha = entry.get("sha256")
        expected_size = entry.get("size_bytes")
        if (
            not isinstance(rel_path, str)
            or "\x00" in rel_path
            or not isinstance(expected_sha, str)
            or not isinstance(expected_size, int)
            or isinstance(expected_size, bool)
            or expected_size < 0
        ):
            failures.append({"path": str(rel_path), "status": "CORRUPT_ENTRY"})
            continue
        try:
            resolved_target, _ = _resolve_within_root(Path(rel_path), root)
        except BaselineLockError as exc:
            failures.append({"path": rel_path, "status": "ESCAPED_ROOT", "detail": str(exc)})
            continue
        if not resolved_target.exists():
            failures.append({"path": rel_path, "status": "MISSING"})
            continue
        try:
            actual_sha, actual_size = _hash_file(resolved_target, max_bytes=max_bytes)
        except BaselineLockError as exc:
            failures.append({"path": rel_path, "status": "UNREADABLE", "detail": str(exc)})
            continue
        if actual_sha != expected_sha or actual_size != expected_size:
            failures.append(
                {
                    "path": rel_path,
                    "status": "TAMPERED",
                    "expected_sha256": expected_sha,
                    "actual_sha256": actual_sha,
                    "expected_size": expected_size,
                    "actual_size": actual_size,
                }
            )
        else:
            verified.append({"path": rel_path, "sha256": actual_sha, "size_bytes": actual_size})

    return {
        "ok": len(failures) == 0 and len(verified) > 0,
        "checked": len(files),
        "verified": verified,
        "failures": failures,
        "created_at_utc": raw.get("created_at_utc"),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Record and check SHA-256 hashes of baseline and golden files (cooperative drift check)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_lock = sub.add_parser("lock", help="Freeze SHA-256 hashes of baseline files.")
    p_lock.add_argument("--manifest", required=True, type=Path, help="Output lock manifest JSON.")
    p_lock.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Allowed root directory (defaults to the manifest's parent directory).",
    )
    p_lock.add_argument("--force", action="store_true", help="Overwrite an existing manifest.")
    p_lock.add_argument(
        "--max-bytes", type=int, default=DEFAULT_MAX_FILE_BYTES, help="Max file size in bytes."
    )
    p_lock.add_argument("files", nargs="+", type=Path, help="Baseline/golden files to lock.")

    for name in ("verify", "status"):
        p_cmd = sub.add_parser(name, help=f"{name.title()} locked baseline files.")
        p_cmd.add_argument("--manifest", required=True, type=Path, help="Lock manifest JSON.")
        p_cmd.add_argument(
            "--root",
            type=Path,
            default=None,
            help="Allowed root directory (defaults to the manifest's parent directory).",
        )
        p_cmd.add_argument("--json", action="store_true", help="Emit JSON output.")
        p_cmd.add_argument(
            "--max-bytes", type=int, default=DEFAULT_MAX_FILE_BYTES, help="Max file size in bytes."
        )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    effective_root = args.root if args.root is not None else args.manifest.resolve().parent
    try:
        if args.command == "lock":
            manifest = lock_files(
                args.manifest,
                args.files,
                root=effective_root,
                force=args.force,
                max_bytes=args.max_bytes,
            )
            print(f"LOCKED {len(manifest['files'])} baseline file(s) -> {args.manifest}")
            for item in manifest["files"]:
                print(f"  {item['sha256'][:12]}  {item['size_bytes']:>10} B  {item['path']}")
            return 0

        report = verify_manifest(args.manifest, root=effective_root, max_bytes=args.max_bytes)
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            status = "PASS" if report["ok"] else "FAIL"
            verified_count = len(report.get("verified", []))
            print(f"BASELINE LOCK {status}: {verified_count}/{report['checked']} verified")
            for item in report.get("verified", []):
                print(f"  OK        {item['sha256'][:12]}  {item['path']}")
            for fail in report.get("failures", []):
                print(f"  {fail['status']:<9} {fail['path']}")
            if report.get("error"):
                print(f"  ERROR: {report['error']}")
        return 0 if report["ok"] else 1
    except BaselineLockError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
