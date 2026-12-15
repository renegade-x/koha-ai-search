# Data card: simulated Koha catalog

**This is a simulation of selected Koha 25.11 tables, filled with public Open Library metadata
plus SYNTHETIC holdings. It is not a real library catalog and not Koha itself.**

## Source
| Item | Value |
|---|---|
| Source | Open Library monthly data dumps, https://openlibrary.org/developers/dumps |
| Files | `ol_dump_works_2026-11-30.txt.gz` (4,123,004,703 bytes, Last-Modified 3 Dec 2026) and `ol_dump_authors_2026-11-30.txt.gz` (793,263,272 bytes), served from archive.org item `ol_dump_2026-11-30` (sizes and dates from HTTP HEAD, saved in `data/raw/dump_head_check.txt`) |
| Download date | 11 Dec 2026 UTC (fetches completed: works 19:29:54, authors 20:04:43; `data/raw/fetch_manifest.json`), which was 12 Dec local time (UTC+5) |
| Route | Preferred route: the dumps were streamed over HTTP and never saved or extracted in full. The API fallback was **not** used. |
| Licence statement | The dumps page itself has no licence statement. The Open Library licensing page (https://openlibrary.org/developers/licensing) says Open Library "does not assert any new copyright or other proprietary rights" over material in its database. It also notes that some contributions may carry existing rights. |

## How the raw subset was taken (`scripts/fetch_openlibrary.py`)
- 859,562 work lines were read from the start of the works dump, which is ordered by work key and so not by topic.
- A work was kept when it had a title (2+ characters, at least 95% ASCII letters) and an author, and its language was English or unspecified. English was also checked heuristically: when there was a description, at least 20% of its words had to be common English cue words. With no description, the title had to contain at least one cue word.
- The script stopped after 30,000 works with a description or first sentence. Up to 8,000 works without text were also kept.
- 38,000 kept works were saved as `data/raw/ol_works_candidates.jsonl.gz`.
- The full authors dump was streamed (15,635,340 lines), keeping the 39,391 of 39,395 needed author keys that were found (`ol_authors_subset.jsonl.gz`).

| Raw file | SHA-256 |
|---|---|
| ol_works_candidates.jsonl.gz | 3ce2ec08f92e692f62a33cec0d78217009862a4c92cfc88aa9124c005e6b44ab |
| ol_authors_subset.jsonl.gz | dcac4b22e19d06fc15c3e648d48430e6d2a880fb466ca76bce82b07b8a751559 |

## Cleaning (`scripts/build_catalog.py`, counts from `data/processed/cleaning_report.json`)
- **Cleaning steps:** Unicode NFKC normalisation. Markdown links, URLs, HTML tags, control characters, `*` and `#` are removed. Open Library "----------" see-also footers are cut off.
- **Caps:** descriptions are capped at **1,000 characters** at a word boundary (5,209 were trimmed). Subjects are capped at 12 per record, each 2 to 100 characters, de-duplicated.
- **Read and dropped:** 38,000 works were read. Drops: 17 empty or junk titles, 34 titles over 300 characters, and 7 with an unresolved author name. That leaves 37,942 clean records.
- **Record groups:** "rich" means at least one subject and a summary of 40+ characters (26,361 in the pool). "Sparse" is everything else (11,581 in the pool).
- **Sampling:** done with `random.Random(42)`. Rich records were taken round-robin over 16 coarse topic categories, so no topic dominates. Then 20 records sharing a normalised title with a chosen record were added (near-duplicates). The rest was filled with sparse records.

## Final catalog (`python scripts/build_catalog.py --n 8000 --seed 42`)
| Measure | Value |
|---|---|
| Records | 8,000 (6,899 rich = 86.2%, 1,101 sparse = 13.8%) |
| Distinct subject headings | 18,308 |
| Authors with more than one record | 144 |
| Items (SYNTHETIC) | 16,061; 818 withdrawn (5.1%), 499 not for loan |
| OPAC-suppressed records (SYNTHETIC) | 259 (3.2%) |
| Items per branch (SYNTHETIC) | MAIN 4,015; NORTH 3,963; SCI 4,131; SOUTH 3,952 |
| catalog.sqlite SHA-256 | 05ef87c8cb7ffe0aae21d0363bf9d9f6a040d73e2eed7c55452ef88ad5e20c4c (a rebuild gave the same hash) |
| Build environment | Python 3.14.5, SQLite 3.50.4 |

Topic distribution (category of best keyword match over subjects):

| Topic | Records | Topic | Records |
|---|---|---|---|
| history | 526 | science | 488 |
| fiction_literature | 522 | nature_travel | 460 |
| law_politics | 510 | programming_computers | 437 |
| art_music | 500 | engineering_technology | 385 |
| children_juvenile | 497 | cooking_food | 278 |
| social_sciences | 496 | sports_recreation | 97 |
| business_economics | 494 | other (no keyword match, incl. sparse) | 1,327 |
| religion_philosophy | 493 | health_medicine | 490 |

The 30 most frequent subject headings are listed in `cleaning_report.json`.

## Tables and simplifications
| Table | Koha 25.11 column names kept | Simplification |
|---|---|---|
| `biblio` | biblionumber, title, subtitle, author | Added `subjects` and `summary` as convenience columns for indexing (copied from metadata). Added `opac_suppressed`, a simulation of the OPAC suppression idea; **it is not the exact Koha field**. Added `private_note`, a SYNTHETIC column for tests only. |
| `biblio_metadata` | id, biblionumber, format, metadata | `metadata` is JSON text, **NOT MARC**. `format` = `json-sim`. |
| `items` | itemnumber, biblionumber, barcode, homebranch, itype, notforloan, withdrawn | All rows are synthetic. |
| `branches` | branchcode, branchname | Four synthetic branches. |
| `biblio_fts`, `biblio_fts_stem` | (none) | SQLite FTS5 indexes for baselines A and B. They do not model Zebra or Elasticsearch. |

Visibility rule (simulated): a record is OPAC-visible if it is not suppressed and has at least one non-withdrawn item. An optional branch limit requires such an item at that homebranch.

## Synthetic parts and test markers
- **Generator:** `scripts/build_catalog.py` creates items, barcodes, branches, suppression flags and private notes with `random.Random(seed)`. Each record has 1 to 3 items; each item has about a 5% chance of being withdrawn and about 3% of being not for loan; about 3% of records are suppressed.
- **Test markers:** 40 synthetic test records, 10 per kind, are drawn from rich, visible records. Their ids are in `data/processed/test_markers.json`. They are excluded from the drafted queries.
  - `suppressed`: opac_suppressed is forced to 1.
  - `withdrawn_only`: every item is withdrawn.
  - `branch_only_SCI`: every item is at SCI. A test user filtering on MAIN must never see them.
  - `private_note`: holds "PATRON-NOTE-DO-NOT-INDEX synthetic test value...". It proves the indexer never reads the field.
- **Mini fixture:** `tests/fixtures/mini_catalog.sqlite` holds 200 records: all 40 marker records plus 160 sampled with seed 43.

## Known limitations
- The English filter is a heuristic. Some transliterated or bilingual titles remain.
- Open Library descriptions vary in quality, and some are publisher blurbs.
- Holdings are random, so availability patterns are not realistic.
- Sampling from the first ~0.86 M dump lines is not a uniform sample of all of Open Library.
