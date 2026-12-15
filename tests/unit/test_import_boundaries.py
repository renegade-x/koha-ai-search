"""Import-boundary check (coupling evidence for Q2(b)).

Rules:
  * rules/ and catalog/ never import anything from kohasearch.ai.
  * search/, web/, review/, audit/ and sidecar/ never import a concrete provider
    (kohasearch.ai.providers.*); they may use the interface in kohasearch.ai.provider.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "kohasearch"


def imported_modules(path: Path) -> set[str]:
    """Absolute module names imported by one file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def files_in(*packages: str) -> list[Path]:
    return [p for pkg in packages for p in sorted((PACKAGE / pkg).rglob("*.py"))]


@pytest.mark.ut
def test_rules_and_catalog_do_not_import_ai():
    offenders = {
        str(p.relative_to(PACKAGE)): sorted(
            m for m in imported_modules(p) if m.startswith("kohasearch.ai")
        )
        for p in files_in("rules", "catalog")
    }
    assert {k: v for k, v in offenders.items() if v} == {}


@pytest.mark.ut
def test_business_and_web_layers_do_not_import_concrete_providers():
    offenders = {
        str(p.relative_to(PACKAGE)): sorted(
            m for m in imported_modules(p) if m.startswith("kohasearch.ai.providers")
        )
        for p in files_in("search", "web", "review", "audit", "sidecar", "rules", "catalog")
    }
    assert {k: v for k, v in offenders.items() if v} == {}
