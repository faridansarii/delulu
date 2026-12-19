"""Tests for multi-agent manifests, SKILL.md compliance, links, and zero-network script safety."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "delulu"
SKILL_MD = SKILL_DIR / "SKILL.md"

MANIFEST_FILES = [
    ROOT / "plugin.json",
    ROOT / ".claude-plugin" / "plugin.json",
    ROOT / ".claude-plugin" / "marketplace.json",
    ROOT / ".cursor-plugin" / "plugin.json",
    ROOT / ".codex-plugin" / "plugin.json",
    ROOT / ".agents" / "plugins" / "marketplace.json",
]

VERSIONED_MANIFESTS = [
    ROOT / "plugin.json",
    ROOT / ".claude-plugin" / "plugin.json",
    ROOT / ".cursor-plugin" / "plugin.json",
    ROOT / ".codex-plugin" / "plugin.json",
]

ALLOWED_IMPORTS = frozenset(
    {
        "__future__",
        "argparse",
        "baseline_lock",
        "datetime",
        "hashlib",
        "json",
        "math",
        "os",
        "pathlib",
        "sys",
        "tempfile",
        "typing",
    }
)
ALLOWED_OS_ATTRS = frozenset({"fdopen", "replace"})
FORBIDDEN_ATTRS = frozenset(
    {
        "os",
        "_os",
        "system",
        "popen",
        "modules",
        "__dict__",
        "__builtins__",
        "__subclasses__",
        "__import__",
        "__loader__",
        "__spec__",
    }
)
FORBIDDEN_CALLS = frozenset(
    {
        "eval",
        "exec",
        "__import__",
        "compile",
        "getattr",
        "setattr",
        "delattr",
        "vars",
        "globals",
        "locals",
    }
)


def _split_frontmatter(text: str) -> tuple[str, str]:
    assert text.startswith("---\n"), "SKILL.md must begin with YAML frontmatter"
    end = text.index("\n---\n", 4)
    return text[4:end], text[end + 5 :]


def test_all_manifests_are_valid_json_and_aligned() -> None:
    versions: set[str] = set()
    for path in MANIFEST_FILES:
        assert path.is_file(), f"Missing manifest: {path}"
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["name"] == "delulu"
        if path in VERSIONED_MANIFESTS:
            versions.add(data["version"])
            assert data["license"] == "MIT"
            assert data["repository"] == "https://github.com/faridansarii/delulu"
    frontmatter, _ = _split_frontmatter(SKILL_MD.read_text(encoding="utf-8"))
    skill_ver_match = re.search(r'^\s*version:\s*"([^"]+)"\s*$', frontmatter, re.MULTILINE)
    assert skill_ver_match is not None, "Missing metadata.version in SKILL.md frontmatter"
    versions.add(skill_ver_match.group(1))
    assert len(versions) == 1, f"Version mismatch across manifests and SKILL.md: {versions}"


def test_skill_md_frontmatter_and_conciseness() -> None:
    text = SKILL_MD.read_text(encoding="utf-8")
    frontmatter, body = _split_frontmatter(text)

    assert "<" not in frontmatter and ">" not in frontmatter, (
        "Avoid XML angle brackets inside YAML frontmatter."
    )
    name_match = re.search(r"^name:\s*([^\s]+)\s*$", frontmatter, re.MULTILINE)
    assert name_match is not None
    name = name_match.group(1)
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)
    assert len(name) <= 64
    assert name == SKILL_DIR.name

    desc_match = re.search(r'^description:\s*"([^"]+)"\s*$', frontmatter, re.MULTILINE)
    assert desc_match is not None, "description must be a quoted single-line YAML string"
    description = desc_match.group(1).strip()
    assert 50 <= len(description) <= 1024
    for keyword in ("delusional", "SHA-256", "0-diff", "Amdahl", "/delulu"):
        assert keyword.lower() in description.lower(), f"Missing keyword {keyword!r} in description"

    # Enforce README's documented SKILL.md line-count claim and CI Python matrix.
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
    line_bound_match = re.search(r"`SKILL\.md`\s+is\s+`<\s*(\d+)`\s+lines", readme_text)
    assert line_bound_match is not None, "Expected SKILL.md line-count claim in README.md"
    max_lines = int(line_bound_match.group(1))
    assert len(text.splitlines()) < max_lines, (
        f"SKILL.md has {len(text.splitlines())} lines, violating README claim < {max_lines}"
    )

    ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    ci_versions = re.findall(r'"(3\.\d+)"', ci_text)
    assert ci_versions, "Expected Python version matrix in ci.yml"
    readme_py_match = re.search(r"Python\s+(3\.\d+)[–-](3\.\d+)", readme_text)
    assert readme_py_match is not None, "Expected Python version range claim in README.md"
    assert readme_py_match.group(1) == ci_versions[0]
    assert readme_py_match.group(2) == ci_versions[-1]
    assert body.strip()


def test_skill_md_relative_links_exist() -> None:
    text = SKILL_MD.read_text(encoding="utf-8")
    for match in re.finditer(r"\[[^\]]+\]\((\./[^)]+)\)", text):
        target = (SKILL_DIR / match.group(1)).resolve()
        assert target.is_file(), f"Broken relative link in SKILL.md: {match.group(1)}"


def _assert_script_ast_allowlisted(source: str, filename: str) -> None:
    tree = ast.parse(source, filename=filename)
    os_aliases: set[str] = {"os"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in ALLOWED_IMPORTS, f"{filename} imports non-allowlisted {top}"
                if top == "os" and alias.asname:
                    os_aliases.add(alias.asname)
        elif isinstance(node, ast.ImportFrom):
            assert node.module is not None
            top = node.module.split(".")[0]
            assert top in ALLOWED_IMPORTS, f"{filename} imports non-allowlisted {top}"
            if top == "os":
                for alias in node.names:
                    assert alias.name in ALLOWED_OS_ATTRS, (
                        f"{filename} imports non-allowlisted os.{alias.name}"
                    )
            else:
                for alias in node.names:
                    assert alias.name not in FORBIDDEN_ATTRS, (
                        f"{filename} imports forbidden attribute {top}.{alias.name}"
                    )
        elif isinstance(node, ast.Attribute):
            assert node.attr not in FORBIDDEN_ATTRS, (
                f"{filename} accesses forbidden attribute .{node.attr}"
            )
            if isinstance(node.value, ast.Name) and node.value.id in os_aliases:
                assert node.attr in ALLOWED_OS_ATTRS, (
                    f"{filename} accesses non-allowlisted {node.value.id}.{node.attr}"
                )
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in FORBIDDEN_CALLS, (
                f"{filename} calls forbidden builtin {node.func.id}"
            )


def test_packaged_scripts_use_only_allowlisted_stdlib_imports() -> None:
    scripts = sorted((SKILL_DIR / "scripts").glob("*.py"))
    assert len(scripts) >= 2
    for script in scripts:
        _assert_script_ast_allowlisted(script.read_text(encoding="utf-8"), script.name)


def test_ast_allowlist_catches_aliased_os_and_indirect_escapes() -> None:
    bad_snippets = [
        'import os as o\no.system("echo hi")\n',
        'import pathlib\npathlib.os.system("echo hi")\n',
        'import tempfile\ntempfile._os.system("echo hi")\n',
        'import sys\nsys.modules["os"].system("echo hi")\n',
        'import os\nos.__dict__["system"]("echo hi")\n',
        'from os import system\nsystem("echo hi")\n',
        "from pathlib import os\n",
        "import urllib.request\n",
    ]
    for snippet in bad_snippets:
        try:
            _assert_script_ast_allowlisted(snippet, "<snippet>")
        except AssertionError:
            continue
        raise AssertionError(f"AST check unexpectedly allowed snippet:\n{snippet}")
