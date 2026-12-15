"""Turn a real pytest JUnit XML run into the test report and the traceability status columns.

    python scripts/make_test_report.py reports/junit.xml

Reads the XML (never hand-written results) and writes:
    reports/test_report.md        per TC-ID: status (Pass/Fail/Blocked/Not run), recorded
                                  properties (measured values) and failure text
    reports/test_summary.csv      group totals in the lecturer's execution-summary format
    docs/TRACEABILITY.csv         fills the actual_result and status columns from the run
Status rules: passed -> Pass; failed/error -> Fail; skipped -> Blocked (with the skip reason);
an ID with no test in the XML -> Not run.
"""

from __future__ import annotations

import csv
import re
import sys
import xml.etree.ElementTree as ET  # noqa: S405 - parsing our own pytest output
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUPS = [
    ("A: Input validation", 1, 5),
    ("B: Business rules", 6, 8),
    ("C: AI component and adapter", 9, 14),
    ("D: Integration and data", 15, 19),
    ("E: Failure injection", 20, 25),
    ("F: AI-specific behavior", 26, 30),
    ("G: Non-functional and security", 31, 34),
    ("H: User interface", 35, 37),
    ("I: Evaluation harness", 38, 39),
]
_TC = re.compile(r"test_tc_(\d{2})")


def parse(xml_path: Path) -> dict[int, list[dict]]:
    """TC number -> list of test case outcomes (a TC can have several test functions)."""
    tree = ET.parse(xml_path)  # noqa: S314
    cases: dict[int, list[dict]] = defaultdict(list)
    for case in tree.iter("testcase"):
        match = _TC.search(case.get("name", ""))
        if not match:
            continue
        outcome, detail = "Pass", ""
        for tag in ("failure", "error"):
            node = case.find(tag)
            if node is not None:
                outcome, detail = "Fail", (node.get("message") or "")[:300]
        skipped = case.find("skipped")
        if skipped is not None:
            outcome, detail = "Blocked", (skipped.get("message") or "")[:300]
        props = {p.get("name"): p.get("value") for p in case.iter("property")}
        cases[int(match.group(1))].append(
            {
                "name": case.get("name"),
                "outcome": outcome,
                "detail": detail,
                "props": props,
                "time": case.get("time"),
            }
        )
    return cases


def parse_named(xml_path: Path) -> dict[str, list[dict]]:
    """Test function name (parameters stripped) -> outcomes, for non-TC tests in TRACEABILITY."""
    tree = ET.parse(xml_path)  # noqa: S314
    named: dict[str, list[dict]] = defaultdict(list)
    for case in tree.iter("testcase"):
        failed = case.find("failure") is not None or case.find("error") is not None
        skipped = case.find("skipped") is not None
        outcome = "Fail" if failed else ("Blocked" if skipped else "Pass")
        named[case.get("name", "").split("[")[0]].append({"outcome": outcome})
    return named


def tc_status(results: list[dict]) -> str:
    """Fail if any fails; Pass if any passes and none fail; Blocked if all skipped."""
    if not results:
        return "Not run"
    outcomes = {r["outcome"] for r in results}
    if "Fail" in outcomes:
        return "Fail"
    if "Pass" in outcomes:
        return "Pass"
    return "Blocked"


def main() -> int:
    """Command-line entry point."""
    xml_path = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "reports" / "junit.xml"
    ).resolve()
    cases = parse(xml_path)
    named = parse_named(xml_path)
    lines = [
        "# Test report (generated from JUnit XML, do not edit by hand)",
        "",
        f"Source: `{xml_path.relative_to(ROOT).as_posix()}`",
        "",
        "| TC | Status | Test functions (outcome) | Measured values / notes |",
        "|---|---|---|---|",
    ]
    summary_rows = []
    for group, first, last in GROUPS:
        counts = defaultdict(int)
        for tc in range(first, last + 1):
            results = cases.get(tc, [])
            status = tc_status(results)
            counts[status] += 1
            funcs = "<br>".join(f"{r['name']} ({r['outcome']})" for r in results) or "-"
            notes = "<br>".join(
                ", ".join(f"{k}={v}" for k, v in r["props"].items()) or r["detail"]
                for r in results
                if r["props"] or r["detail"]
            )
            lines.append(f"| TC-{tc:02d} | {status} | {funcs} | {notes.replace('|', '/')} |")
        summary_rows.append(
            [
                group,
                last - first + 1,
                counts["Pass"],
                counts["Fail"],
                counts["Blocked"],
                counts["Not run"],
            ]
        )
    total = [sum(r[i] for r in summary_rows) for i in range(1, 6)]
    lines += [
        "",
        "## Execution summary",
        "",
        "| Group | Total | Passed | Failed | Blocked | Not run |",
        "|---|---|---|---|---|---|",
    ]
    lines += [f"| {' | '.join(map(str, r))} |" for r in summary_rows]
    lines.append(f"| Total | {' | '.join(map(str, total))} |")
    (ROOT / "reports" / "test_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with (ROOT / "reports" / "test_summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["group", "total", "passed", "failed", "blocked", "not_run"])
        writer.writerows(summary_rows + [["Total", *total]])
    trace_path = ROOT / "docs" / "TRACEABILITY.csv"
    if trace_path.exists():
        with trace_path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            fields = list(reader.fieldnames or [])
            rows = list(reader)
        for row in rows:
            ids = [int(n) for n in re.findall(r"TC-(\d{2})", row.get("test_ids", ""))]
            names = re.findall(r"\btest_\w+", row.get("test_ids", ""))
            if not ids and not names:  # no automated test can show this requirement
                row["status"] = "Not run"
                row["actual_result"] = "Not run: no automated test verifies this requirement"
                continue
            found = [(f"TC-{n:02d}", tc_status(cases.get(n, []))) for n in ids]
            found += [(name, tc_status(named.get(name, []))) for name in names]
            row["status"] = "; ".join(f"{label} {status}" for label, status in found)
            all_pass = all(status == "Pass" for _, status in found)
            row["actual_result"] = (
                "all linked tests passed" if all_pass else "see reports/test_report.md"
            )
        with trace_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    print("\n".join(lines[-13:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
