"""Cross-platform task runner (same targets as the Makefile, for machines without make).

python scripts/tasks.py test | test-all | coverage | lint | eval | data | index | queries | pool
                        | secrets | import-graph | report | retention | web
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
COV_PKGS = ["rules", "search", "sidecar", "ai"]

TASKS: dict[str, list[list[str]]] = {
    "fetch": [
        [PY, "scripts/fetch_openlibrary.py", "--max-candidates", "30000", "--max-sparse", "8000"]
    ],
    "data": [[PY, "scripts/build_catalog.py", "--n", "8000", "--seed", "42"]],
    "index": [[PY, "scripts/build_index.py"]],
    "queries": [[PY, "scripts/make_queries.py", "--seed", "42"]],
    "pool": [[PY, "scripts/make_judging_pool.py", "--depth", "10", "--seed", "42"]],
    "test": [[PY, "-m", "pytest", "-m", "not real_model", "--junitxml=reports/junit.xml"]],
    "test-all": [
        [
            PY,
            "-m",
            "pytest",
            "--junitxml=reports/junit.xml",
            *[f"--cov=src/kohasearch/{p}" for p in COV_PKGS],
            "--cov-report=term-missing",
            "--cov-report=xml:reports/coverage.xml",
            "--cov-report=html:reports/coverage_html",
        ]
    ],
    "report": [[PY, "scripts/make_test_report.py", "reports/junit.xml"]],
    "coverage": [
        [
            PY,
            "-m",
            "pytest",
            "-m",
            "not real_model",
            "-q",
            *[f"--cov=src/kohasearch/{p}" for p in COV_PKGS],
            "--cov-report=term-missing",
            "--cov-report=xml:reports/coverage.xml",
            "--cov-report=html:reports/coverage_html",
        ]
    ],
    "lint": [
        [PY, "-m", "ruff", "check", "src", "tests", "scripts"],
        [PY, "-m", "ruff", "format", "--check", "src", "tests", "scripts"],
    ],
    "eval": [[PY, "scripts/run_eval.py", "--split", "dev", "--seed", "42"]],
    "import-graph": [[PY, "scripts/import_graph.py"]],
    "secrets": [[PY, "scripts/scan_secrets.py", "--json-out", "reports/secret_scan.json"]],
    "retention": [[PY, "-m", "kohasearch.cli", "retention"]],
    "web": [[PY, "-m", "kohasearch.web.app"]],
}


def main() -> int:
    """Run the named task; stop at the first failing command."""
    if len(sys.argv) != 2 or sys.argv[1] not in TASKS:
        print(f"usage: python scripts/tasks.py [{' | '.join(TASKS)}]")
        return 2
    for command in TASKS[sys.argv[1]]:
        print("+", " ".join(command), flush=True)
        code = subprocess.run(command, cwd=ROOT, check=False).returncode
        if code != 0:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
