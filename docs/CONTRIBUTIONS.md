# Contributions

Task IDs and names are from Assignment 1. Owners follow the agreed split. **Status describes the repository state, not who typed the code.** The first draft of the code was generated with Claude Code (see `docs/AI_CODING_LOG.md`). Each owner must review, understand and commit their part from their own git identity. Hours are left for the humans to fill in.

| Task | Name | Owner | Status | Actual hours |
|---|---|---|---|---|
| T01 | Pin Koha version and scope | Shared | Done (simulation of Koha 25.11 documented) | |
| T02 | Read search code and draw baseline | Shared | Done in A1/A2; baseline simulated in `search/lexical.py` | |
| T03 | Obtain approved catalog export | Hassan | Replaced by Open Library dumps (see DECISIONS) | |
| T04 | Clean public bibliographic fields | Hassan | Draft done (`scripts/fetch_openlibrary.py`, `build_catalog.py`); review pending | |
| T05 | Create and judge query set | Hassan | Queries drafted and pool built; **human review and judging not done** | |
| T06 | Tune traditional baseline | Talal | Baseline B implemented; **tuning on dev labels not done** | |
| T07 | Build embedding index | Hassan | Draft done (`ai/indexer.py`, `ai/vector_store.py`, `scripts/build_index.py`) | |
| T08 | Connect search adapter and fusion | Talal | Draft done (`search/adapter.py`, `search/rank_fusion.py`) | |
| T09 | Add validation and fallback | Talal | Draft done (`rules/`, adapter fallback) | |
| T10 | Run relevance and load tests | Talal | Tests and load script done; **relevance metrics wait for labels** | |
| T11 | Review privacy and failure cases | Talal | PrivacyGuard and failure-injection tests done; human review pending | |
| T12 | Write report and evidence log | Hassan | Evidence files produced; **report not written** | |
| Shared | Skeleton, config, logging, CI | Shared | Done; first commit by one member, reviewed by the other | |

## Commit authorship
The first commits were all made on 15 Dec 2026 from Muhammad Hassan Khan's machine and git identity, with Claude Code as co-author. They record work already drafted on 11-12 Dec 2026, so the commit dates are not the dates the code was written. Muhammad Talal Nasir has no commits in that first set. Talal's reviews, corrections and tuning should be committed from Talal's own identity.
