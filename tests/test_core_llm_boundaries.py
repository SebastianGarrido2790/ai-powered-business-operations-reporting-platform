"""Import-boundary tests for the LLM gateway (SDD 001 FR-LG-08, AC-07)."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "src" / "app"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_core_llm_has_zero_sourcing_imports() -> None:
    for path in sorted((ROOT / "core" / "llm").rglob("*.py")):
        for name in _imports(path):
            assert not name.startswith("app.modules"), f"{path}: {name}"
            assert "sourcing" not in name, f"{path}: {name}"


def test_api_layer_never_imports_core_llm() -> None:
    api_paths = list((ROOT / "api").rglob("*.py")) + list(
        (ROOT / "modules" / "sourcing" / "api").rglob("*.py")
    )
    assert api_paths
    for path in api_paths:
        for name in _imports(path):
            assert not name.startswith("app.core.llm"), f"{path}: {name}"


def test_no_langchain_or_langgraph_imports_in_src() -> None:
    for path in sorted(ROOT.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        for name in _imports(path):
            assert not name.startswith(("langchain", "langgraph")), f"{path}: {name}"
