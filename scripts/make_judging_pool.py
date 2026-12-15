"""Build the blind judging pool (labels left EMPTY).

    python scripts/make_judging_pool.py --depth 10 --seed 42

For every query in data/eval/queries.csv, runs methods A, B, C and D (plus D_raw, the hybrid
ranking before the display rule) and takes the top `depth` records of each. The union per
query is shuffled with the seed so judges cannot tell which method found what.

Writes:
    data/eval/judging_pool.csv     query_id, query_text, biblionumber, title, author, subjects,
                                   summary_snippet, relevant, judge, notes  (relevant/judge EMPTY)
    data/eval/pool_provenance.csv  query_id, biblionumber, rank_A .. rank_D, rank_D_raw
                                   (keep away from judges)
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kohasearch.app_factory import build_services  # noqa: E402
from kohasearch.config import load_dotenv_file, load_settings  # noqa: E402
from kohasearch.evaluation.harness import load_queries, run_methods  # noqa: E402

POOL_METHODS = ("A", "B", "C", "D", "D_raw")


def main() -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depth", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--queries", type=Path, default=ROOT / "data" / "eval" / "queries.csv")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "data" / "eval")
    args = parser.parse_args()
    load_dotenv_file()
    settings = load_settings()
    services = build_services(settings)
    services.adapter.warm_up()
    queries = load_queries(args.queries, "all")
    runs = run_methods(services.adapter, settings.path("paths.catalog_db"), queries, args.depth)
    rng = random.Random(args.seed)
    pool_rows, provenance_rows = [], []
    for query in queries:
        ranks: dict[int, dict[str, int]] = {}
        for run in (r for r in runs if r.query_id == query["query_id"]):
            for position, biblionumber in enumerate(run.ranked, start=1):
                ranks.setdefault(biblionumber, {})[run.method] = position
        ids = sorted(ranks)
        rng.shuffle(ids)
        records = services.catalog.get_records(ids)
        for biblionumber in ids:
            record = records[biblionumber]
            summary = (record.get("summary") or "")[:300]
            pool_rows.append(
                [
                    query["query_id"],
                    query["query_text"],
                    biblionumber,
                    record["title"],
                    record.get("author") or "",
                    record.get("subjects") or "",
                    summary,
                    "",
                    "",
                    "",
                ]
            )
            provenance_rows.append(
                [
                    query["query_id"],
                    biblionumber,
                    *[ranks[biblionumber].get(m, "") for m in POOL_METHODS],
                ]
            )
    with (args.out_dir / "judging_pool.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "query_id",
                "query_text",
                "biblionumber",
                "title",
                "author",
                "subjects",
                "summary_snippet",
                "relevant",
                "judge",
                "notes",
            ]
        )
        writer.writerows(pool_rows)
    with (args.out_dir / "pool_provenance.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["query_id", "biblionumber", *[f"rank_{m}" for m in POOL_METHODS]])
        writer.writerows(provenance_rows)
    services.adapter.close()
    print(
        f"pool rows: {len(pool_rows)} for {len(queries)} queries "
        f"(mean {len(pool_rows) / max(1, len(queries)):.1f} records per query)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
