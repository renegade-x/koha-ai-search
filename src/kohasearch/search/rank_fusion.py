"""RankFusion: Reciprocal Rank Fusion (Cormack et al., 2009) of two ranked id lists.

score(d) = sum over lists containing d of 1 / (k + rank(d)), rank starting at 1.
Scores are computed with exact fractions so equal scores really are equal.
Tie-break (deterministic): higher lexical rank first (a lexical rank of 1 beats 2;
records with no lexical rank come after those with one), then lower biblionumber.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class FusedItem:
    """One fused record with where it came from."""

    biblionumber: int
    score: float
    source: str  # lexical | semantic | both
    lexical_rank: int | None
    semantic_rank: int | None


def _first_ranks(ids: list[int]) -> dict[int, int]:
    """1-based rank of each id, keeping only the first occurrence of duplicates."""
    ranks: dict[int, int] = {}
    for position, biblionumber in enumerate(ids, start=1):
        ranks.setdefault(biblionumber, position)
    return ranks


class RankFusion:
    """Merges a lexical and a semantic ranking."""

    def __init__(self, k: int = 60) -> None:
        if k <= 0:
            raise ValueError("k must be positive")
        self.k = k

    def fuse(self, lexical: list[int], semantic: list[int]) -> list[FusedItem]:
        """Return the merged list, one entry per biblionumber, best first."""
        lex_ranks = _first_ranks(lexical)
        sem_ranks = _first_ranks(semantic)
        items: list[tuple[Fraction, FusedItem]] = []
        for biblionumber in set(lex_ranks) | set(sem_ranks):
            lex = lex_ranks.get(biblionumber)
            sem = sem_ranks.get(biblionumber)
            score = Fraction(0)
            if lex is not None:
                score += Fraction(1, self.k + lex)
            if sem is not None:
                score += Fraction(1, self.k + sem)
            if lex is not None and sem is not None:
                source = "both"
            elif lex is not None:
                source = "lexical"
            else:
                source = "semantic"
            items.append((score, FusedItem(biblionumber, float(score), source, lex, sem)))
        no_rank = len(lex_ranks) + len(sem_ranks) + 1
        items.sort(
            key=lambda pair: (
                -pair[0],
                pair[1].lexical_rank if pair[1].lexical_rank is not None else no_rank,
                pair[1].biblionumber,
            )
        )
        return [item for _, item in items]
