"""Phase 6: forbid direct imports of removed legacy package paths."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]

_LEGACY_ROOTS = (
    "ecosystem.memory",
    "ecosystem.graph",
    "ecosystem.execution",
    "ecosystem.evals",
    "ecosystem.registry",
    "ecosystem.control_plane",
    "ecosystem.governance",
    "ecosystem.connectors",
    "ecosystem.channels",
    "ecosystem.voice",
    "ecosystem.office",
    "ecosystem.llm",
    "ecosystem.serving",
    "ecosystem.hardware",
    "ecosystem.seaf",
    "ecosystem.self_model",
    "ecosystem.cognition",
)

_SCAN_ROOTS = (
    _REPO_ROOT / "ecosystem",
    _REPO_ROOT / "apps",
    _REPO_ROOT / "tests",
    _REPO_ROOT / "scripts",
)


def _iter_py_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for p in root.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        out.append(p)
    return sorted(out)


def _legacy_imports_in_file(path: Path, legacy_roots: tuple[str, ...]) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return []

    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                for root in legacy_roots:
                    if mod == root or mod.startswith(root + "."):
                        bad.append(f"{path.relative_to(_REPO_ROOT)}: import {mod}")
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            mod = node.module
            for root in legacy_roots:
                if mod == root or mod.startswith(root + "."):
                    bad.append(f"{path.relative_to(_REPO_ROOT)}: from {mod} import ...")
    return bad


_APPS_ALLOWLIST = frozenset({"ecosystem/runtime_surface/api/__init__.py"})


def _apps_imports_in_file(path: Path) -> list[str]:
    """Detect ``import apps`` / ``from apps...`` (boundary: apps is app shell, not core)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return []

    rel = path.relative_to(_REPO_ROOT)
    if rel.as_posix() in _APPS_ALLOWLIST:
        return []

    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                if mod == "apps" or mod.startswith("apps."):
                    bad.append(f"{rel}: import {mod}")
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue
            mod = node.module
            if mod == "apps" or mod.startswith("apps."):
                bad.append(f"{rel}: from {mod} import ...")
    return bad


class ArchitectureImportPolicyTests(unittest.TestCase):
    def test_no_legacy_ecosystem_package_imports(self) -> None:
        violations: list[str] = []
        for base in _SCAN_ROOTS:
            if not base.is_dir():
                continue
            for py in _iter_py_files(base):
                violations.extend(_legacy_imports_in_file(py, _LEGACY_ROOTS))
        self.assertEqual(
            violations,
            [],
            "Use canonical architecture imports (domains, intelligence, kernel, governance_layer, evaluation_layer, …):\n"
            + "\n".join(violations),
        )

    def test_ecosystem_does_not_import_apps_except_runtime_surface_api(self) -> None:
        violations: list[str] = []
        eco = _REPO_ROOT / "ecosystem"
        if not eco.is_dir():
            self.skipTest("ecosystem/ not present")
        for py in _iter_py_files(eco):
            violations.extend(_apps_imports_in_file(py))
        self.assertEqual(
            violations,
            [],
            "ecosystem/ must not import apps (app shell). Wire via runtime_surface/api only:\n"
            + "\n".join(violations),
        )


if __name__ == "__main__":
    unittest.main()
