"""Stream the Open Library Works and Authors dumps and keep a small candidate subset.

The dumps are several GB, so they are never saved or extracted in full. The script
reads the gzip stream over HTTP line by line, keeps works that pass simple filters,
and stops once enough candidates are collected. It then streams the Authors dump
once and keeps only the authors referenced by the kept works.

Outputs (in data/raw/):
    ol_works_candidates.jsonl.gz   one kept work JSON per line (raw, uncleaned)
    ol_authors_subset.jsonl.gz     {"key": ..., "name": ...} per kept author
    fetch_manifest.json            URLs, resolved dump file names, dates, counts, hashes

Usage:
    python scripts/fetch_openlibrary.py --max-candidates 30000 --max-sparse 8000
    python scripts/fetch_openlibrary.py --authors-only   # rerun only the author pass
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
WORKS_URL = "https://openlibrary.org/data/ol_dump_works_latest.txt.gz"
AUTHORS_URL = "https://openlibrary.org/data/ol_dump_authors_latest.txt.gz"
USER_AGENT = "koha-ai-search-coursework/0.1 (student project, CSE325)"

# Minimal English cue words. A record is kept only if its text looks English
# (or the work has no language and the title contains a cue word). Heuristic,
# documented in docs/DATA_CARD.md.
ENGLISH_CUES = {
    "the",
    "of",
    "and",
    "to",
    "in",
    "a",
    "an",
    "for",
    "with",
    "on",
    "is",
    "how",
    "your",
    "from",
    "by",
    "at",
    "its",
    "this",
    "that",
    "are",
    "be",
    "as",
    "it",
    "his",
    "her",
    "their",
    "you",
    "we",
    "into",
    "about",
    "new",
    "guide",
    "history",
    "introduction",
    "book",
    "story",
    "life",
    "world",
    "art",
    "science",
}


def open_stream(url: str) -> tuple[io.TextIOWrapper, str]:
    """Open a gzip dump over HTTP as a text stream. Returns (stream, final_url)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    response = urllib.request.urlopen(request, timeout=60)  # noqa: S310 (fixed https URL)
    final_url = response.geturl()
    gz = gzip.GzipFile(fileobj=response)
    return io.TextIOWrapper(gz, encoding="utf-8", errors="replace"), final_url


def text_value(value: object) -> str:
    """Open Library stores some text as {"type": "/type/text", "value": ...}."""
    if isinstance(value, dict):
        return str(value.get("value", ""))
    if isinstance(value, str):
        return value
    return ""


def english_ratio(text: str) -> float:
    """Share of word tokens that are common English cue words."""
    tokens = [t.strip(".,;:!?()\"'").lower() for t in text.split()]
    tokens = [t for t in tokens if t]
    if not tokens:
        return 0.0
    return sum(1 for t in tokens if t in ENGLISH_CUES) / len(tokens)


def ascii_letter_ratio(text: str) -> float:
    """Share of letters that are ASCII letters."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if c.isascii()) / len(letters)


def keep_work(work: dict) -> bool:
    """Light pre-filter applied while streaming. Full cleaning is in build_catalog.py."""
    title = str(work.get("title") or "").strip()
    if len(title) < 2 or ascii_letter_ratio(title) < 0.95:
        return False
    if not work.get("authors"):
        return False
    languages = [
        lang.get("key", "") for lang in work.get("languages", []) if isinstance(lang, dict)
    ]
    if languages and "/languages/eng" not in languages:
        return False
    description = text_value(work.get("description"))
    first_sentence = text_value(work.get("first_sentence"))
    body = description or first_sentence
    if body:
        return ascii_letter_ratio(body) >= 0.95 and english_ratio(body) >= 0.2
    # Sparse record: rely on the title for the English check.
    return english_ratio(title) > 0


def sha256_file(path: Path) -> str:
    """SHA-256 of a file on disk."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_works(max_candidates: int, max_sparse: int, max_lines: int, out_path: Path) -> dict:
    """Stream the works dump and keep candidates.

    max_candidates counts works with a description or first sentence ("text" works).
    Works without text ("sparse") are kept only until max_sparse is reached.
    Stops at max_candidates text works or max_lines lines read.
    """
    stream, final_url = open_stream(WORKS_URL)
    read = kept = with_body = 0
    start = time.time()
    with gzip.open(out_path, "wt", encoding="utf-8") as out:
        for line in stream:
            read += 1
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 5:
                continue
            try:
                work = json.loads(parts[4])
            except json.JSONDecodeError:
                continue
            if keep_work(work):
                has_text = bool(
                    text_value(work.get("description")) or text_value(work.get("first_sentence"))
                )
                if has_text or (kept - with_body) < max_sparse:
                    out.write(json.dumps(work, ensure_ascii=False, sort_keys=True) + "\n")
                    kept += 1
                    with_body += int(has_text)
            if read % 100000 == 0:
                elapsed = time.time() - start
                print(
                    f"works: read={read} kept={kept} with_body={with_body} {elapsed:.0f}s",
                    flush=True,
                )
            if with_body >= max_candidates or read >= max_lines:
                break
    stream.close()
    return {
        "source_url": WORKS_URL,
        "resolved_url": final_url,
        "lines_read": read,
        "candidates_kept": kept,
        "candidates_with_text": with_body,
    }


def collect_author_keys(works_path: Path) -> set[str]:
    """All author keys referenced by the kept works."""
    keys: set[str] = set()
    with gzip.open(works_path, "rt", encoding="utf-8") as handle:
        for line in handle:
            work = json.loads(line)
            for role in work.get("authors", []):
                author = role.get("author") if isinstance(role, dict) else None
                if isinstance(author, dict) and author.get("key"):
                    keys.add(author["key"])
    return keys


def fetch_authors(needed: set[str], out_path: Path) -> dict:
    """Stream the full authors dump once and keep only the needed keys."""
    stream, final_url = open_stream(AUTHORS_URL)
    read = found = 0
    start = time.time()
    with gzip.open(out_path, "wt", encoding="utf-8") as out:
        for line in stream:
            read += 1
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 5 or parts[1] not in needed:
                continue
            try:
                author = json.loads(parts[4])
            except json.JSONDecodeError:
                continue
            out.write(
                json.dumps(
                    {"key": parts[1], "name": author.get("name", "")},
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
            found += 1
            if read % 1000000 == 0:
                print(f"authors: read={read} found={found} {time.time() - start:.0f}s", flush=True)
            if found >= len(needed):
                break
    stream.close()
    return {
        "source_url": AUTHORS_URL,
        "resolved_url": final_url,
        "lines_read": read,
        "authors_needed": len(needed),
        "authors_found": found,
    }


def main() -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-candidates", type=int, default=30000)
    parser.add_argument("--max-sparse", type=int, default=8000)
    parser.add_argument("--max-lines", type=int, default=6_000_000)
    parser.add_argument("--authors-only", action="store_true")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    works_path = RAW_DIR / "ol_works_candidates.jsonl.gz"
    authors_path = RAW_DIR / "ol_authors_subset.jsonl.gz"
    manifest_path = RAW_DIR / "fetch_manifest.json"
    manifest: dict = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    if not args.authors_only:
        manifest["works"] = fetch_works(
            args.max_candidates, args.max_sparse, args.max_lines, works_path
        )
        manifest["works"]["fetched_at_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
        manifest["works"]["output_sha256"] = sha256_file(works_path)
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    needed = collect_author_keys(works_path)
    manifest["authors"] = fetch_authors(needed, authors_path)
    manifest["authors"]["fetched_at_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
    manifest["authors"]["output_sha256"] = sha256_file(authors_path)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
