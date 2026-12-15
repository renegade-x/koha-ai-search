"""Write the package import graph of src/kohasearch as Mermaid and DOT.

    python scripts/import_graph.py

Reads `import` / `from ... import` statements with the ast module (no code is executed) and
groups modules by sub-package (rules, catalog, ai, search, sidecar, review, audit, web,
evaluation). Writes reports/import_graph.mmd and reports/import_graph.dot, and prints any
edge that breaks a layering rule (rules/ or catalog/ importing ai/).
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "kohasearch"
FORBIDDEN = {("rules", "ai"), ("catalog", "ai")}


def package_of(module: str) -> str | None:
    """'kohasearch.ai.providers.fake' -> 'ai'; top-level modules keep their own name."""
    parts = module.split(".")
    if parts[0] != "kohasearch" or len(parts) < 2:
        return None
    return parts[1]


def edges() -> set[tuple[str, str]]:
    """(from_package, to_package) pairs found in the source tree."""
    found: set[tuple[str, str]] = set()
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC.parent).with_suffix("")
        source_pkg = package_of(".".join(rel.parts))
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            for name in names:
                target = package_of(name)
                if source_pkg and target and target != source_pkg:
                    found.add((source_pkg, target))
    return found


def main() -> int:
    """Write both graph files and report layering violations."""
    found = sorted(edges())
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    mermaid = ["graph LR"] + [f"    {a} --> {b}" for a, b in found]
    (reports / "import_graph.mmd").write_text("\n".join(mermaid) + "\n", encoding="utf-8")
    dot = ["digraph kohasearch {", "    rankdir=LR;"]
    dot += [f'    "{a}" -> "{b}";' for a, b in found]
    dot.append("}")
    (reports / "import_graph.dot").write_text("\n".join(dot) + "\n", encoding="utf-8")
    violations = [edge for edge in found if edge in FORBIDDEN]
    print(f"{len(found)} package edges written to reports/import_graph.mmd and .dot")
    print("layering violations:", violations or "none")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
