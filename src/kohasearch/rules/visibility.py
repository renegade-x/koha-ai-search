"""VisibilityValidator: Koha-style OPAC visibility rules (deterministic, no AI imports).

Simulated rules (documented in docs/DATA_CARD.md, not exact Koha code):
  1. The biblio must exist in the catalog.
  2. It must not be OPAC-suppressed (opac_suppressed = 0).
  3. At least one item must not be withdrawn.
  4. If a branch limit is given, at least one non-withdrawn item must be at that homebranch.
  5. If an item-type limit is given, at least one non-withdrawn item must have that itype
     (and be at the branch, when both limits are given).

It always runs on the final fused list for every method, not only on AI candidates.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from kohasearch.catalog.repositories import CatalogRepository, VisibilityFacts

REASON_NOT_FOUND = "not_found"
REASON_SUPPRESSED = "opac_suppressed"
REASON_NO_ITEM = "no_available_item"
REASON_BRANCH = "branch_limit"
REASON_ITYPE = "itype_limit"
REASON_BAD_ID = "invalid_id"


def visibility_reason(
    facts: VisibilityFacts | None, branch: str | None = None, itype: str | None = None
) -> str | None:
    """Pure rule: return None if visible, otherwise the reason code for dropping it."""
    if facts is None:
        return REASON_NOT_FOUND
    if facts.opac_suppressed:
        return REASON_SUPPRESSED
    live_items = [item for item in facts.items if not item.withdrawn]
    if not live_items:
        return REASON_NO_ITEM
    if branch is not None:
        live_items = [item for item in live_items if item.homebranch == branch]
        if not live_items:
            return REASON_BRANCH
    if itype is not None:
        live_items = [item for item in live_items if item.itype == itype]
        if not live_items:
            return REASON_ITYPE
    return None


@dataclass(frozen=True)
class VisibilityResult:
    """Ids that passed, in input order, plus what was dropped and why."""

    visible_ids: list[int]
    dropped_ids: list[int] = field(default_factory=list)
    dropped_reasons: dict[str, int] = field(default_factory=dict)

    @property
    def dropped_count(self) -> int:
        """Total number of dropped ids."""
        return len(self.dropped_ids)


class VisibilityValidator:
    """Applies visibility_reason() to a list of candidate ids using current catalog data."""

    def __init__(self, catalog: CatalogRepository) -> None:
        self._catalog = catalog

    def filter(
        self, candidate_ids: list[object], branch: str | None = None, itype: str | None = None
    ) -> VisibilityResult:
        """Keep ids that pass every rule. Order is preserved; duplicates keep the first."""
        clean_ids: list[int] = []
        reasons: Counter[str] = Counter()
        dropped: list[int] = []
        for raw in candidate_ids:
            if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
                reasons[REASON_BAD_ID] += 1
                continue
            clean_ids.append(raw)
        facts = self._catalog.get_visibility_facts(sorted(set(clean_ids)))
        visible: list[int] = []
        seen: set[int] = set()
        for biblionumber in clean_ids:
            if biblionumber in seen:
                continue
            seen.add(biblionumber)
            reason = visibility_reason(facts.get(biblionumber), branch, itype)
            if reason is None:
                visible.append(biblionumber)
            else:
                dropped.append(biblionumber)
                reasons[reason] += 1
        return VisibilityResult(visible, dropped, dict(sorted(reasons.items())))
