"""Result dataclasses returned by SearchAdapter."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ResultItem:
    """One record shown to the patron.

    similarity is the raw cosine similarity (a ranking signal, not a probability) and is
    None for records found only by lexical search. band is high / medium / low or None.
    """

    biblionumber: int
    title: str
    author: str
    rank: int
    source: str  # lexical | semantic | both
    label: str  # Exact match | AI related (tentative) | AI related (reviewed ...)
    similarity: float | None
    band: str | None
    candidate_id: str | None = None


@dataclass
class SearchResult:
    """Everything the web layer, CLI and evaluation harness need from one search."""

    run_id: str
    method: str
    status: str  # ok | fallback | empty
    items: list[ResultItem]
    ranked_ids: list[int]  # visible fused ranking before the display rule
    shown_ids: list[int] = field(default_factory=list)  # every shown record (all pages), in order
    pending_review: int = 0
    fallback_used: bool = False
    fallback_reason: str | None = None
    model_version: str | None = None
    index_built_at: str | None = None
    lexical_count: int = 0
    semantic_count: int = 0
    fused_count: int = 0
    dropped_count: int = 0
    dropped_reasons: dict[str, int] = field(default_factory=dict)
    latency_ms: dict[str, float] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)

    @property
    def exact_items(self) -> list[ResultItem]:
        """Items found by the standard (lexical) search."""
        return [i for i in self.items if i.source in ("lexical", "both")]

    @property
    def ai_items(self) -> list[ResultItem]:
        """Semantic-only items shown with an AI label."""
        return [i for i in self.items if i.source == "semantic"]
