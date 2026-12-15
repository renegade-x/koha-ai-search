# Third-party libraries, models and data

Versions are the ones installed and tested (Python 3.14.5, Windows 11, CPU). Licences are as published by each project; check the project page before redistribution.

## Data
| Name | Version | Licence / terms |
|---|---|---|
| Open Library Works dump | `ol_dump_works_2026-11-30.txt.gz` | No licence on the dumps page. The Open Library licensing page says it "does not assert any new copyright or other proprietary rights" over its database material, and that some contributions may carry existing rights. Hosted by the Internet Archive (archive.org terms of use). |
| Open Library Authors dump | `ol_dump_authors_2026-11-30.txt.gz` | Same as above. |

## Models (downloaded from Hugging Face, run locally)
| Name | Revision (commit) | Licence |
|---|---|---|
| sentence-transformers/all-MiniLM-L6-v2 | 1110a243fdf4706b3f48f1d95db1a4f5529b4d41 | Apache-2.0 (model card) |
| sentence-transformers/paraphrase-MiniLM-L3-v2 | 4ca70771034acceecb2e72475f72050fcdde4ddc | Apache-2.0 (model card) |

## Runtime libraries (`requirements.txt`)
| Library | Version | Licence |
|---|---|---|
| torch | 2.15.0 | BSD-3-Clause |
| sentence-transformers | 6.3.0 | Apache-2.0 |
| transformers | 5.27.1 | Apache-2.0 |
| huggingface_hub | 2.7.0 | Apache-2.0 |
| tokenizers | 0.23.3 | Apache-2.0 |
| safetensors | 0.8.0 | Apache-2.0 |
| numpy | 2.5.5 | BSD-3-Clause |
| Flask | 3.1.3 | BSD-3-Clause |
| Werkzeug | 3.1.9 | BSD-3-Clause |
| Jinja2 | 3.1.6 | BSD-3-Clause |
| PyYAML | 6.0.4 | MIT |
| psutil | 7.2.2 | BSD-3-Clause |

Transitive dependencies (scipy, scikit-learn and others) are pulled in by sentence-transformers. Run `pip freeze` for the full list.

## Development tools (`requirements-dev.txt`)
| Tool | Version | Licence |
|---|---|---|
| pytest | 9.2.0 | MIT |
| pytest-cov | 7.1.0 | MIT |
| pytest-timeout | 2.4.0 | MIT |
| coverage | 7.18.0 | Apache-2.0 |
| ruff | 0.17.7 | MIT |
| radon | 6.0.1 | MIT |
| detect-secrets | 1.5.0 | Apache-2.0 |

## Standard library and other components
- SQLite 3.50.4 (bundled with Python, public domain), using the FTS5 extension.
- **Algorithm:** Reciprocal Rank Fusion. G. V. Cormack, C. L. A. Clarke, S. Büttcher, SIGIR 2009.
- **Method:** Sentence-BERT. N. Reimers and I. Gurevych, 2019.
- **AI coding tool:** Claude Code (Anthropic) wrote the first draft of this repository; see `docs/AI_CODING_LOG.md`.
