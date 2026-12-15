"""Secret scan of the working tree and (if it exists) the full git history.

Uses detect-secrets (pinned in requirements-dev.txt). gitleaks is not required.
    python scripts/scan_secrets.py --json-out reports/secret_scan.json
Working tree: every project file except the venv, generated data, caches and binaries.
History: every commit's patch (git log -p --all) is written to a temporary file and scanned,
so a secret that was committed and later deleted is still found.
Exit code 0 = no findings, 1 = findings, 2 = scanner missing.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = {
    ".venv",
    ".git",
    "results",
    "logs",
    "htmlcov",
    "coverage_html",  # generated coverage pages (git-ignored); file hashes look like secrets
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "raw",
    "processed",
    "vectors",
    "models",
}
EXCLUDED_SUFFIXES = {".sqlite", ".npy", ".gz", ".docx", ".pdf", ".pyc", ".png", ".jpg"}

# Left out of the history scan: scanner output, and the SHA-256 hashes of the data files.
HISTORY_EXCLUDES = [
    ":(exclude,glob)**/secret_scan*",
    ":(exclude)data/processed/build_manifest.json",
    ":(exclude)data/raw/fetch_manifest.json",
    ":(exclude)data/raw/fetch_log.txt",
]


def scanner_command() -> list[str] | None:
    """detect-secrets executable next to the running Python, or on PATH."""
    exe = shutil.which("detect-secrets", path=str(Path(sys.executable).parent)) or shutil.which(
        "detect-secrets"
    )
    return [exe] if exe else None


def tree_files() -> list[str]:
    """Every project file except the virtualenv, caches, generated data and binaries.

    The list is built here (not with --all-files plus a regex) so it works the same on
    Windows and Linux path separators.
    """
    files = []
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if not path.is_file() or path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        if any(part in EXCLUDED_DIRS for part in rel.parts[:-1]):
            continue
        if path.name == ".env":  # local secrets file: git-ignored, never committed
            continue
        if path.name.startswith("secret_scan"):  # earlier scan reports contain hashes
            continue
        files.append(rel.as_posix())
    return files


def run_scan(cmd: list[str], files: list[str], cwd: Path) -> dict:
    """Run detect-secrets in UTF-8 mode and return its JSON report.

    Without UTF-8 mode, detect-secrets on Windows silently skips files it cannot decode (D-05).
    """
    out = subprocess.run(
        [*cmd, "scan", *files],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=True,
        env={**os.environ, "PYTHONUTF8": "1"},
        encoding="utf-8",
    )
    return json.loads(out.stdout)


def scan_tree(cmd: list[str]) -> dict:
    """Scan all project files in the working tree."""
    files = tree_files()
    report = run_scan(cmd, files, ROOT)
    report["files_scanned"] = len(files)
    return report


def scan_history(cmd: list[str]) -> dict:
    """Scan the patches of every commit, if this is a git repository with commits."""
    git = shutil.which("git")
    if git is None:
        return {"status": "git not found"}
    probe = subprocess.run(
        [git, "rev-parse", "--verify", "HEAD"], capture_output=True, cwd=ROOT, check=False
    )
    if probe.returncode != 0:
        return {"status": "no commits yet (history not scanned)"}
    log = subprocess.run(
        [git, "log", "-p", "--all", "--no-color", "--", ".", *HISTORY_EXCLUDES],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
        encoding="utf-8",
        errors="replace",
    )
    with tempfile.TemporaryDirectory() as tmp:
        patch = Path(tmp) / "history.patch"
        patch.write_text(log.stdout, encoding="utf-8")
        results = run_scan(cmd, [str(patch)], Path(tmp)).get("results", {})
    return {
        "status": "scanned",
        "findings": sum(len(v) for v in results.values()),
        "results": results,
    }


def main() -> int:
    """Run both scans and write a JSON report."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--json-out", type=Path, default=ROOT / "reports" / "secret_scan.json")
    args = parser.parse_args()
    cmd = scanner_command()
    if cmd is None:
        print("detect-secrets is not installed (pip install -r requirements-dev.txt)")
        return 2
    tree = scan_tree(cmd)
    history = scan_history(cmd)
    report = {
        "tool": "detect-secrets",
        "version": tree.get("version"),
        "generated_at": tree.get("generated_at"),
        "files_scanned": tree.get("files_scanned"),
        "results": tree.get("results", {}),
        "history": history,
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    tree_count = sum(len(v) for v in report["results"].values())
    print(
        f"working tree findings: {tree_count}; history: {history.get('status')} "
        f"findings={history.get('findings', 0)}"
    )
    return 0 if tree_count == 0 and not history.get("findings") else 1


if __name__ == "__main__":
    sys.exit(main())
