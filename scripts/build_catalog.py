"""Build data/processed/catalog.sqlite from the raw Open Library subset, deterministically.

    python scripts/build_catalog.py --n 8000 --seed 42

Inputs (from scripts/fetch_openlibrary.py):
    data/raw/ol_works_candidates.jsonl.gz, data/raw/ol_authors_subset.jsonl.gz
Outputs:
    data/processed/catalog.sqlite          simulated Koha tables (see docs/DATA_CARD.md)
    data/processed/cleaning_report.json    counts at each cleaning step
    data/processed/test_markers.json       ids of the synthetic "poisoned" test records
    data/processed/build_manifest.json     input and output SHA-256 hashes, parameters
    tests/fixtures/mini_catalog.sqlite     200-record sample for unit tests (--mini-out)

Bibliographic text (title, author, subjects, description) comes from Open Library.
Items, branches, barcodes, suppression flags and private notes are SYNTHETIC, generated
with random.Random(seed).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kohasearch.catalog.db import create_schema, rebuild_fts  # noqa: E402

RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

MAX_SUMMARY_CHARS = 1000
MAX_SUBJECTS = 12
MIN_RICH_SUMMARY_CHARS = 40
RICH_SHARE = 0.86  # target share of rich records (rest are sparse)

BRANCHES = [
    ("MAIN", "Main Library (synthetic)"),
    ("NORTH", "North Branch (synthetic)"),
    ("SOUTH", "South Branch (synthetic)"),
    ("SCI", "Science Library (synthetic)"),
]
ITYPES = [("BK", 0.9), ("REF", 0.1)]
PRIVATE_NOTE = "PATRON-NOTE-DO-NOT-INDEX synthetic test value, never index or display"

# Coarse topic categories used for stratified sampling and the data card. A record gets
# the category whose keywords match most of its subjects (ties: order below).
CATEGORIES: list[tuple[str, tuple[str, ...]]] = [
    (
        "programming_computers",
        ("computer", "programming", "software", "internet", "data processing", "algorithm"),
    ),
    (
        "engineering_technology",
        ("engineering", "technology", "electric", "mechanical", "industrial", "machinery"),
    ),
    (
        "science",
        ("science", "physics", "chemistry", "biology", "mathematics", "astronomy", "geology"),
    ),
    (
        "health_medicine",
        ("health", "medicine", "medical", "disease", "nursing", "nutrition", "psychiatry"),
    ),
    ("cooking_food", ("cooking", "cookery", "recipes", "food", "baking", "wine")),
    ("children_juvenile", ("juvenile", "children", "picture book", "child")),
    ("fiction_literature", ("fiction", "novel", "poetry", "drama", "literature", "stories")),
    ("history", ("history", "historical", "war", "civilization", "biography")),
    ("law_politics", ("law", "legal", "politics", "government", "political", "constitution")),
    (
        "business_economics",
        ("business", "economics", "economic", "finance", "management", "marketing"),
    ),
    ("art_music", ("art", "painting", "music", "architecture", "photography", "design")),
    ("religion_philosophy", ("religion", "christian", "bible", "philosophy", "spiritual", "islam")),
    (
        "social_sciences",
        ("social", "sociology", "education", "psychology", "anthropology", "family"),
    ),
    (
        "nature_travel",
        ("nature", "animals", "travel", "geography", "plants", "environment", "garden"),
    ),
    ("sports_recreation", ("sports", "games", "recreation", "hobbies", "outdoor")),
]

_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")
_JUNK_TITLE = re.compile(
    r"^(untitled|no title|unknown|title|\[?n/?a\]?|test|-+|\?+)$", re.IGNORECASE
)


def clean_text(value: str) -> str:
    """NFKC, strip markup, links and control characters, collapse whitespace."""
    text = unicodedata.normalize("NFKC", value)
    text = text.split("----------")[0]  # Open Library "see also" footers start with dashes
    text = _MD_LINK.sub(r"\1", text)
    text = _URL.sub(" ", text)
    text = _TAG.sub(" ", text)
    text = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in text)
    text = text.replace("*", " ").replace("#", " ")
    return _SPACES.sub(" ", text).strip()


def cap(text: str, limit: int) -> str:
    """Trim to limit characters at a word boundary."""
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + " ..."


def text_value(value: object) -> str:
    """Open Library text fields may be plain strings or {"value": ...} objects."""
    if isinstance(value, dict):
        return str(value.get("value", ""))
    return value if isinstance(value, str) else ""


def sha256_file(path: Path) -> str:
    """SHA-256 of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def categorise(subjects: list[str]) -> str:
    """Pick the topic category matching most subjects."""
    joined = [s.lower() for s in subjects]
    best, best_hits = "other", 0
    for name, keywords in CATEGORIES:
        hits = sum(1 for s in joined if any(k in s for k in keywords))
        if hits > best_hits:
            best, best_hits = name, hits
    return best


def load_authors(path: Path) -> dict[str, str]:
    """Author key -> cleaned name."""
    names: dict[str, str] = {}
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            name = clean_text(str(row.get("name") or ""))
            if name:
                names[row["key"]] = name
    return names


def clean_records(works_path: Path, authors: dict[str, str], report: dict) -> list[dict]:
    """Apply cleaning rules; count every drop by reason."""
    dropped: Counter[str] = Counter()
    seen_keys: set[str] = set()
    records: list[dict] = []
    read = 0
    with gzip.open(works_path, "rt", encoding="utf-8") as handle:
        for line in handle:
            read += 1
            work = json.loads(line)
            key = str(work.get("key", ""))
            if not key or key in seen_keys:
                dropped["duplicate_or_missing_key"] += 1
                continue
            seen_keys.add(key)
            title = clean_text(str(work.get("title") or ""))
            if len(title) < 2 or not re.search(r"[A-Za-z]{2}", title) or _JUNK_TITLE.match(title):
                dropped["empty_or_junk_title"] += 1
                continue
            if len(title) > 300:
                dropped["title_too_long"] += 1
                continue
            author_keys = [
                role["author"]["key"]
                for role in work.get("authors", [])
                if isinstance(role, dict)
                and isinstance(role.get("author"), dict)
                and role["author"].get("key")
            ]
            names = [authors[k] for k in author_keys if k in authors]
            if not names:
                dropped["author_name_not_resolved"] += 1
                continue
            subjects: list[str] = []
            for subject in work.get("subjects", []) or []:
                value = clean_text(str(subject)).strip(" .")
                if 2 <= len(value) <= 100 and value.lower() not in {s.lower() for s in subjects}:
                    subjects.append(value)
            subjects = subjects[:MAX_SUBJECTS]
            summary = clean_text(
                text_value(work.get("description")) or text_value(work.get("first_sentence"))
            )
            if summary and len(summary) > MAX_SUMMARY_CHARS:
                report["summaries_trimmed"] = report.get("summaries_trimmed", 0) + 1
            summary = cap(summary, MAX_SUMMARY_CHARS)
            records.append(
                {
                    "ol_key": key,
                    "title": title,
                    "subtitle": clean_text(str(work.get("subtitle") or "")) or None,
                    "author": "; ".join(dict.fromkeys(names[:3])),
                    "subjects": subjects,
                    "summary": summary or None,
                    "first_publish_date": str(work.get("first_publish_date") or "") or None,
                }
            )
    report["works_read"] = read
    report["dropped"] = dict(sorted(dropped.items()))
    report["clean_records"] = len(records)
    return records


def is_rich(record: dict) -> bool:
    """Rich = at least one subject and a summary of reasonable length."""
    return bool(record["subjects"]) and len(record["summary"] or "") >= MIN_RICH_SUMMARY_CHARS


def stratified_sample(pool: list[dict], target: int, rng: random.Random) -> list[dict]:
    """Round-robin over topic categories so no single topic dominates."""
    by_cat: dict[str, list[dict]] = {}
    for record in pool:
        by_cat.setdefault(record["topic"], []).append(record)
    for records in by_cat.values():
        rng.shuffle(records)
    chosen: list[dict] = []
    order = sorted(by_cat)
    while len(chosen) < target and any(by_cat.values()):
        for cat in order:
            if by_cat[cat] and len(chosen) < target:
                chosen.append(by_cat[cat].pop())
    return chosen


def norm_title(title: str) -> str:
    """Normalised title used to find near-duplicate works."""
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def add_near_duplicates(chosen: list[dict], pool: list[dict], max_pairs: int) -> int:
    """Add records from the pool that share a normalised title with a chosen record."""
    chosen_keys = {r["ol_key"] for r in chosen}
    by_title: dict[str, list[dict]] = {}
    for record in pool:
        by_title.setdefault(norm_title(record["title"]), []).append(record)
    added = 0
    for record in list(chosen):
        if added >= max_pairs:
            break
        for other in by_title.get(norm_title(record["title"]), []):
            if other["ol_key"] not in chosen_keys:
                chosen.append(other)
                chosen_keys.add(other["ol_key"])
                added += 1
                break
    return added


def synthetic_items(biblionumber: int, rng: random.Random, next_item: int) -> list[tuple]:
    """1 to 3 synthetic items: random branch, ~5% withdrawn, ~3% not for loan."""
    rows = []
    for _ in range(rng.randint(1, 3)):
        branch = rng.choice(BRANCHES)[0]
        itype = "REF" if rng.random() < ITYPES[1][1] else "BK"
        withdrawn = 1 if rng.random() < 0.05 else 0
        notforloan = 1 if rng.random() < 0.03 else 0
        rows.append(
            (next_item, biblionumber, f"39{next_item:010d}", branch, itype, notforloan, withdrawn)
        )
        next_item += 1
    return rows


def write_db(path: Path, records: list[dict], items: list[tuple]) -> None:
    """Create the SQLite file from scratch."""
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    create_schema(conn)
    conn.executemany("INSERT INTO branches VALUES (?, ?)", BRANCHES)
    for r in records:
        conn.execute(
            "INSERT INTO biblio(biblionumber, title, subtitle, author, subjects, summary, "
            "opac_suppressed, private_note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                r["biblionumber"],
                r["title"],
                r["subtitle"],
                r["author"],
                "; ".join(r["subjects"]) or None,
                r["summary"],
                r["opac_suppressed"],
                r["private_note"],
            ),
        )
        metadata = {
            "note": "JSON simulation of selected fields, NOT real MARC",
            "source": "Open Library",
            "ol_work_key": r["ol_key"],
            "subjects": r["subjects"],
            "description": r["summary"],
            "first_publish_date": r["first_publish_date"],
            "record_group": r["group"],
            "topic": r["topic"],
            "synthetic_flags": r["flags"],
        }
        conn.execute(
            "INSERT INTO biblio_metadata(id, biblionumber, format, metadata) VALUES (?, ?, ?, ?)",
            (
                r["biblionumber"],
                r["biblionumber"],
                "json-sim",
                json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            ),
        )
    conn.executemany("INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?)", items)
    conn.commit()
    rebuild_fts(conn)
    conn.execute("VACUUM")
    conn.close()


def build(n: int, seed: int, mini_out: Path | None, mini_n: int) -> dict:
    """Main build. Returns the cleaning report."""
    works_path = RAW / "ol_works_candidates.jsonl.gz"
    authors_path = RAW / "ol_authors_subset.jsonl.gz"
    for path in (works_path, authors_path):
        if not path.exists():
            raise SystemExit(f"Missing {path}. Run scripts/fetch_openlibrary.py first.")
    report: dict = {
        "parameters": {
            "n": n,
            "seed": seed,
            "max_summary_chars": MAX_SUMMARY_CHARS,
            "min_rich_summary_chars": MIN_RICH_SUMMARY_CHARS,
        }
    }
    authors = load_authors(authors_path)
    report["authors_resolved"] = len(authors)
    records = clean_records(works_path, authors, report)
    records.sort(key=lambda r: r["ol_key"])  # fixed order before any random step
    for record in records:
        record["topic"] = categorise(record["subjects"])
        record["group"] = "rich" if is_rich(record) else "sparse"
    rich_pool = [r for r in records if r["group"] == "rich"]
    sparse_pool = [r for r in records if r["group"] == "sparse"]
    report["pool"] = {"rich": len(rich_pool), "sparse": len(sparse_pool)}

    rng = random.Random(seed)
    rich_target = round(n * RICH_SHARE)
    chosen = stratified_sample(rich_pool, rich_target, rng)
    near_dups = add_near_duplicates(chosen, records, max_pairs=20)
    sparse_target = max(0, n - len(chosen))
    sparse_shuffled = list(sparse_pool)
    rng.shuffle(sparse_shuffled)
    chosen_keys = {r["ol_key"] for r in chosen}
    chosen += [r for r in sparse_shuffled if r["ol_key"] not in chosen_keys][:sparse_target]
    chosen.sort(key=lambda r: r["ol_key"])
    report["near_duplicate_records_added"] = near_dups

    items: list[tuple] = []
    next_item = 1
    for number, record in enumerate(chosen, start=1):
        record["biblionumber"] = number
        record["opac_suppressed"] = 1 if rng.random() < 0.03 else 0
        record["private_note"] = None
        record["flags"] = ["suppressed_random"] if record["opac_suppressed"] else []
        rows = synthetic_items(number, rng, next_item)
        next_item += len(rows)
        items.extend(rows)

    markers = make_test_markers(chosen, items, rng)
    write_db(PROCESSED / "catalog.sqlite", chosen, items)
    write_reports(chosen, items, markers, report, n, seed, works_path, authors_path)
    if mini_out is not None:
        write_mini(chosen, items, markers, mini_out, mini_n, seed)
    return report


def make_test_markers(chosen: list[dict], items: list[tuple], rng: random.Random) -> dict:
    """Pick distinct rich, visible records and turn them into synthetic test records."""
    candidates = [r for r in chosen if r["group"] == "rich" and not r["opac_suppressed"]]
    picked = rng.sample(candidates, 40)
    groups = {
        "suppressed": picked[0:10],
        "withdrawn_only": picked[10:20],
        "branch_only_SCI": picked[20:30],
        "private_note": picked[30:40],
    }
    index = {row[1]: [] for row in items}
    for position, row in enumerate(items):
        index[row[1]].append(position)
    for record in groups["suppressed"]:
        record["opac_suppressed"] = 1
        record["flags"].append("test_suppressed")
    for record in groups["withdrawn_only"]:
        for pos in index[record["biblionumber"]]:
            row = list(items[pos])
            row[6] = 1
            items[pos] = tuple(row)
        record["flags"].append("test_withdrawn_only")
    for record in groups["branch_only_SCI"]:
        for pos in index[record["biblionumber"]]:
            row = list(items[pos])
            row[3], row[6] = "SCI", 0
            items[pos] = tuple(row)
        record["flags"].append("test_branch_only_SCI")
    for record in groups["private_note"]:
        record["private_note"] = PRIVATE_NOTE
        record["flags"].append("test_private_note")
    return {
        "note": "Synthetic test records. Text is real Open Library data; flags are synthetic.",
        "private_note_value": PRIVATE_NOTE,
        "branch_filter_test": {"filtered_branch": "MAIN", "records_only_at": "SCI"},
        **{name: sorted(r["biblionumber"] for r in recs) for name, recs in groups.items()},
    }


def write_reports(
    chosen: list[dict],
    items: list[tuple],
    markers: dict,
    report: dict,
    n: int,
    seed: int,
    works_path: Path,
    authors_path: Path,
) -> None:
    """cleaning_report.json, test_markers.json and build_manifest.json."""
    report["final"] = {
        "records": len(chosen),
        "rich": sum(1 for r in chosen if r["group"] == "rich"),
        "sparse": sum(1 for r in chosen if r["group"] == "sparse"),
        "suppressed": sum(1 for r in chosen if r["opac_suppressed"]),
        "items": len(items),
        "items_withdrawn": sum(1 for row in items if row[6]),
        "items_notforloan": sum(1 for row in items if row[5]),
        "records_with_private_note": sum(1 for r in chosen if r["private_note"]),
        "authors_with_multiple_records": sum(
            1 for c in Counter(r["author"] for r in chosen).values() if c > 1
        ),
        "topic_distribution": dict(sorted(Counter(r["topic"] for r in chosen).items())),
        "items_per_branch": dict(sorted(Counter(row[3] for row in items).items())),
    }
    subject_counts = Counter(s.lower() for r in chosen for s in r["subjects"])
    report["final"]["top_subjects"] = subject_counts.most_common(30)
    report["final"]["distinct_subjects"] = len(subject_counts)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    (PROCESSED / "cleaning_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (PROCESSED / "test_markers.json").write_text(json.dumps(markers, indent=2), encoding="utf-8")
    manifest = {
        "parameters": {"n": n, "seed": seed},
        "inputs": {p.name: sha256_file(p) for p in (works_path, authors_path)},
        "outputs": {"catalog.sqlite": sha256_file(PROCESSED / "catalog.sqlite")},
        "sqlite_version": sqlite3.sqlite_version,
        "python": sys.version.split()[0],
    }
    (PROCESSED / "build_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def write_mini(
    chosen: list[dict], items: list[tuple], markers: dict, out: Path, mini_n: int, seed: int
) -> None:
    """Small fixture: every test marker record plus a seeded sample of the rest."""
    marker_ids = {i for key, ids in markers.items() if isinstance(ids, list) for i in ids}
    rng = random.Random(seed + 1)
    others = [r for r in chosen if r["biblionumber"] not in marker_ids]
    sample = rng.sample(others, max(0, mini_n - len(marker_ids)))
    keep = sorted(
        [r for r in chosen if r["biblionumber"] in marker_ids] + sample,
        key=lambda r: r["biblionumber"],
    )
    keep_ids = {r["biblionumber"] for r in keep}
    out.parent.mkdir(parents=True, exist_ok=True)
    write_db(out, keep, [row for row in items if row[1] in keep_ids])
    (out.parent / "mini_test_markers.json").write_text(
        json.dumps(markers, indent=2), encoding="utf-8"
    )


def main() -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--n", type=int, default=8000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--mini-out", type=Path, default=ROOT / "tests" / "fixtures" / "mini_catalog.sqlite"
    )
    parser.add_argument("--mini-n", type=int, default=200)
    parser.add_argument("--no-mini", action="store_true")
    args = parser.parse_args()
    report = build(args.n, args.seed, None if args.no_mini else args.mini_out, args.mini_n)
    print(json.dumps(report["final"], indent=2)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
