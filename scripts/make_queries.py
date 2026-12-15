"""Draft query candidates from the catalog content (NO relevance labels).

    python scripts/make_queries.py --seed 42 --per-group 14

Writes:
    data/eval/queries.csv       query_id, group, query_text, split, drafted_by, notes
    data/eval/query_origin.csv  query_id, source_biblionumber, template  (error analysis only;
                                keep it away from judges so they stay blind)
Every query is a "script template" draft. The humans must review, edit or delete them
(see data/eval/JUDGING_GUIDE.md). The dev/test split is assigned here, before any tuning,
and the script refuses to overwrite an existing queries.csv unless --force is given.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "data" / "eval"
GROUPS = ["short_title", "known_item", "subject", "long_natural", "spelling_variant", "rare_topic"]
STOP = set("a an and the of in on for to with by from at as is its into your how what".split())
LONG_TEMPLATES = [
    "I am looking for a book about {a} and {b}",
    "books that explain {a} for beginners",
    "something to read about {a} in the context of {b}",
    "a good introduction to {a}",
    "what should I read to understand {a} and {b}",
]


def content_words(text: str) -> list[str]:
    """Lowercase words of 4+ letters that are not stop words."""
    return [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 4 and w not in STOP]


def subject_phrase(subject: str) -> str:
    """'Water-supply -- Massachusetts' -> 'water supply'."""
    head = subject.split("--")[0].split(",")[0]
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", head.lower())).strip()


def make_typo(word: str, rng: random.Random) -> str:
    """Swap two adjacent interior letters (keeps first and last letter)."""
    if len(word) < 5:
        return word + word[-1]
    i = rng.randrange(1, len(word) - 2)
    return word[:i] + word[i + 1] + word[i] + word[i + 2 :]


def load_records(db: Path, exclude: set[int]) -> list[dict]:
    """Visible, non-marker records with subjects parsed."""
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT b.biblionumber, b.title, b.author, b.subjects, b.summary FROM biblio b "
        "WHERE b.opac_suppressed = 0 AND EXISTS (SELECT 1 FROM items i WHERE "
        "i.biblionumber = b.biblionumber AND i.withdrawn = 0) ORDER BY b.biblionumber"
    ).fetchall()
    conn.close()
    records = []
    for r in rows:
        if r["biblionumber"] in exclude:
            continue
        record = dict(r)
        record["subject_list"] = [s.strip() for s in (r["subjects"] or "").split(";") if s.strip()]
        records.append(record)
    return records


def draft(records: list[dict], per_group: int, rng: random.Random) -> list[dict]:
    """Produce per_group queries for each group. Each comes from a different record."""
    phrase_counts = Counter(subject_phrase(s) for r in records for s in r["subject_list"])
    used: set[int] = set()
    queries: list[dict] = []
    pool = list(records)
    rng.shuffle(pool)

    def take(group: str, make) -> None:
        made = 0
        for record in pool:
            if made >= per_group:
                break
            if record["biblionumber"] in used:
                continue
            result = make(record)
            if result is None:
                continue
            text, template = result
            text = re.sub(r"\s+", " ", text).strip()
            if not text or any(q["query_text"] == text for q in queries):
                continue
            used.add(record["biblionumber"])
            queries.append(
                {
                    "group": group,
                    "query_text": text,
                    "source": record["biblionumber"],
                    "template": template,
                }
            )
            made += 1

    def short_title(r):
        words = content_words(r["title"])
        return (
            (" ".join(words[:2]), "first two content words of title") if len(words) >= 2 else None
        )

    def known_item(r):
        title_words = r["title"].split()
        if len(title_words) < 2 or not r["author"]:
            return None
        surname = r["author"].split(";")[0].split()[-1]
        return (
            f"{' '.join(title_words[:8])} {surname}",
            "title (max 8 words) + first author surname",
        )

    def subject(r):
        for s in r["subject_list"]:
            phrase = subject_phrase(s)
            if len(phrase) >= 4 and phrase_counts[phrase] >= 3:
                return phrase, "one subject heading used by 3+ records"
        return None

    def long_natural(r):
        phrases = [subject_phrase(s) for s in r["subject_list"] if len(subject_phrase(s)) >= 4]
        phrases = list(dict.fromkeys(phrases))
        if len(phrases) < 2 or not r["summary"]:
            return None
        template = rng.choice(LONG_TEMPLATES)
        return template.format(a=phrases[0], b=phrases[1]), f"template: {template}"

    def spelling(r):
        words = r["title"].split()[:5]
        if len(words) < 2:
            return None
        longest = max(range(len(words)), key=lambda i: len(re.sub(r"\W", "", words[i])))
        clean = re.sub(r"\W", "", words[longest])
        if len(clean) < 5:
            return None
        words[longest] = make_typo(clean, rng)
        return " ".join(words), "first 5 title words, one adjacent-letter swap in longest word"

    def rare(r):
        for s in r["subject_list"]:
            phrase = subject_phrase(s)
            if len(phrase) >= 6 and phrase_counts[phrase] <= 2 and len(phrase.split()) <= 5:
                return f"books on {phrase}", "subject heading used by at most 2 records"
        return None

    for group, maker in zip(
        GROUPS, [short_title, known_item, subject, long_natural, spelling, rare], strict=True
    ):
        take(group, maker)
    return queries


def assign_splits(queries: list[dict], rng: random.Random, dev_share: float) -> None:
    """Stratified dev/test split per group, then shuffled query ids."""
    for group in GROUPS:
        members = [q for q in queries if q["group"] == group]
        rng.shuffle(members)
        n_dev = round(len(members) * dev_share)
        for i, q in enumerate(members):
            q["split"] = "dev" if i < n_dev else "test"
    rng.shuffle(queries)
    for i, q in enumerate(queries, start=1):
        q["query_id"] = f"Q{i:03d}"


def main() -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--per-group", type=int, default=14)
    parser.add_argument("--dev-share", type=float, default=0.4)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "processed" / "catalog.sqlite")
    parser.add_argument("--out-dir", type=Path, default=EVAL)
    parser.add_argument("--force", action="store_true", help="overwrite an existing queries.csv")
    args = parser.parse_args()
    out = args.out_dir / "queries.csv"
    if out.exists() and not args.force:
        print(
            f"{out} exists. The split must never change after tuning starts. Use --force only "
            "if no tuning or judging has happened yet."
        )
        return 1
    markers_path = args.db.parent / "test_markers.json"
    exclude: set[int] = set()
    if markers_path.exists():
        markers = json.loads(markers_path.read_text(encoding="utf-8"))
        exclude = {i for v in markers.values() if isinstance(v, list) for i in v}
    rng = random.Random(args.seed)
    queries = draft(load_records(args.db, exclude), args.per_group, rng)
    assign_splits(queries, rng, args.dev_share)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["query_id", "group", "query_text", "split", "drafted_by", "notes"])
        for q in sorted(queries, key=lambda q: q["query_id"]):
            writer.writerow(
                [
                    q["query_id"],
                    q["group"],
                    q["query_text"],
                    q["split"],
                    "script template",
                    "DRAFT: review, edit or delete before judging",
                ]
            )
    with (args.out_dir / "query_origin.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["query_id", "source_biblionumber", "template"])
        for q in sorted(queries, key=lambda q: q["query_id"]):
            writer.writerow([q["query_id"], q["source"], q["template"]])
    counts = Counter((q["group"], q["split"]) for q in queries)
    print(f"wrote {len(queries)} queries to {out}")
    for group in GROUPS:
        print(f"  {group:17s} dev={counts[(group, 'dev')]} test={counts[(group, 'test')]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
