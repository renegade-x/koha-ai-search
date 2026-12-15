"""SearchAdapter: the only entry point the web layer, CLI and evaluation harness call.

It depends on the EmbeddingProvider interface only (never a concrete model class).
Methods: A default lexical, B tuned lexical, C dense only, D hybrid (lexical + dense, RRF).
Any AI problem (flag off, provider failure, timeout, malformed output, empty or stale
index) returns the lexical results with fallback_used=True and a reason code.
"""

from __future__ import annotations

import concurrent.futures
import logging
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from kohasearch.ai.provider import (
    EmbeddingProvider,
    MalformedResponse,
    ProviderError,
    validate_embeddings,
)
from kohasearch.ai.vector_store import StaleIndexError, VectorStore
from kohasearch.audit.search_audit import SearchAudit
from kohasearch.catalog.repositories import CatalogRepository
from kohasearch.config import Settings
from kohasearch.rules.privacy import PrivacyGuard
from kohasearch.rules.sanitise import query_hash, sanitise_query
from kohasearch.rules.uncertainty import (
    ACTION_DROP,
    ACTION_PENDING_REVIEW,
    ACTION_SHOW_EXACT,
    ACTION_SHOW_REVIEWED,
    ACTION_SHOW_TENTATIVE,
    LABEL_EXACT,
    LABEL_REVIEWED,
    LABEL_TENTATIVE,
    display_action,
    uncertainty_band,
)
from kohasearch.rules.validation import SearchRequest, ValidationError, validate_search_request
from kohasearch.rules.visibility import VisibilityResult, VisibilityValidator
from kohasearch.search.lexical import LexicalSearcher
from kohasearch.search.models import ResultItem, SearchResult
from kohasearch.search.rank_fusion import FusedItem, RankFusion
from kohasearch.sidecar.repositories import CandidateRow, SidecarRepository

logger = logging.getLogger("kohasearch.adapter")

_LABELS = {
    ACTION_SHOW_EXACT: LABEL_EXACT,
    ACTION_SHOW_TENTATIVE: LABEL_TENTATIVE,
    ACTION_SHOW_REVIEWED: LABEL_REVIEWED,
}

REASON_AI_DISABLED = "ai_disabled"
REASON_NO_PROVIDER = "provider_unavailable"
REASON_INDEX_EMPTY = "index_empty"
REASON_TIMEOUT = "timeout"
REASON_INVALID_OUTPUT = "malformed_response"


@dataclass
class SemanticOutcome:
    """What the semantic stage produced: hits, or a fallback reason."""

    hits: list[tuple[int, float]]
    reason: str | None = None
    model_version: str | None = None


@dataclass(frozen=True)
class _Shown:
    """One record that will be displayed, with its label."""

    item: FusedItem
    label: str
    band: str | None
    similarity: float | None


class _StageTimer:
    """Runs a stage function and records its duration in milliseconds."""

    def __init__(self) -> None:
        self.latency: dict[str, float] = {}

    def run(self, name: str, func, *args):
        start = time.perf_counter()
        try:
            return func(*args)
        finally:
            self.latency[name] = round((time.perf_counter() - start) * 1000, 3)


class SearchAdapter:
    """Orchestrates validation, lexical and semantic search, fusion, rules and logging."""

    def __init__(
        self,
        settings: Settings,
        catalog: CatalogRepository,
        lexical: LexicalSearcher,
        sidecar: SidecarRepository,
        audit: SearchAudit,
        guard: PrivacyGuard,
        hash_salt: str,
        provider: EmbeddingProvider | None = None,
        store: VectorStore | None = None,
    ) -> None:
        self.settings = settings
        self.catalog = catalog
        self.lexical = lexical
        self.sidecar = sidecar
        self.audit = audit
        self.guard = guard
        self.provider = provider
        self.store = store
        self._salt = hash_salt
        self.validator = VisibilityValidator(catalog)
        self.fusion = RankFusion(int(settings.get("fusion.k")))
        self.timeout_s = int(settings.get("ai.timeout_ms")) / 1000.0
        self.top_k = int(settings.get("ai.top_k"))
        self.depth = int(settings.get("search.candidate_depth"))
        self.page_size = int(settings.get("search.page_size"))
        self.high = float(settings.get("uncertainty.sim_threshold_high"))
        self.low = float(settings.get("uncertainty.sim_threshold_low"))
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=8, thread_name_prefix="semantic"
        )
        self.cold_start_ms: float | None = None

    @property
    def ai_enabled(self) -> bool:
        """The ai.enabled feature flag."""
        return bool(self.settings.get("ai.enabled"))

    def warm_up(self) -> float | None:
        """Load the model before serving so loading time is not inside the time budget."""
        if self.provider is None or not self.ai_enabled:
            return None
        try:
            self.cold_start_ms = round(self.provider.warm_up(), 1)
        except ProviderError as exc:
            logger.warning("warm-up failed: %s", exc.reason_code)
        return self.cold_start_ms

    def _semantic_call(self, query: str) -> list[tuple[int, float]]:
        """Embed the query, validate the output and query the vector store (runs in a thread)."""
        assert self.provider is not None and self.store is not None
        info = self.provider.info()
        self.store.check_compatible(info.version, info.dimension)
        vectors = validate_embeddings(self.provider.embed([query]), 1, info.dimension)
        hits = self.store.search(vectors[0], self.top_k)
        for biblionumber, similarity in hits:
            if (
                isinstance(biblionumber, bool)
                or not isinstance(biblionumber, int)
                or biblionumber <= 0
            ):
                raise MalformedResponse("vector store returned an invalid record id")
            if not -1.0001 <= similarity <= 1.0001:
                raise MalformedResponse("similarity outside [-1, 1]")
        return hits

    def search(self, raw: Mapping[str, object]) -> SearchResult:
        """Run one search. Raises ValidationError for invalid input (nothing else escapes).

        Stages: validate -> lexical -> semantic (time budget) -> fuse -> visibility rules
        -> uncertainty/display rule -> store -> page -> audit. Each stage is a method below.
        """
        started = time.perf_counter()
        timer = _StageTimer()
        run_id = str(uuid.uuid4())

        request, clean_query = timer.run("validate_ms", self._validate, raw, run_id)
        qhash = query_hash(clean_query, self._salt)
        method = "A" if request.standard_only else request.method

        lexical_ids = timer.run("lexical_ms", self._lexical_stage, method, clean_query)
        outcome = timer.run("semantic_ms", self._semantic_stage, method, clean_query)
        if method == "C" and outcome.reason is not None:
            # Dense-only cannot run: fall back to the standard (A) lexical results.
            lexical_ids = self.lexical.search("A", clean_query, self.depth)

        similarity = dict(outcome.hits)
        fused = timer.run(
            "fusion_ms", self.fusion.fuse, lexical_ids, [bib for bib, _ in outcome.hits]
        )
        fused, visibility, flags = timer.run(
            "visibility_ms", self._visibility_stage, fused, similarity, request
        )
        shown, to_store, pending = timer.run(
            "rules_ms", self._display_stage, fused, similarity, method, qhash
        )

        status = "fallback" if outcome.reason is not None else ("ok" if shown else "empty")
        candidate_ids = timer.run(
            "store_ms", self._store_stage, run_id, qhash, method, status, outcome, to_store, flags
        )
        items = self._page(shown, request.page, candidate_ids)
        timer.latency["total_ms"] = round((time.perf_counter() - started) * 1000, 3)

        result = SearchResult(
            run_id=run_id,
            method=method,
            status=status,
            items=items,
            ranked_ids=[item.biblionumber for item in fused],
            shown_ids=[entry.item.biblionumber for entry in shown],
            pending_review=pending,
            fallback_used=outcome.reason is not None,  # the "standard only" switch is a choice
            fallback_reason=outcome.reason,
            model_version=outcome.model_version,
            index_built_at=self.store.built_at if self.store is not None else None,
            lexical_count=len(lexical_ids),
            semantic_count=len(outcome.hits),
            fused_count=len(fused),
            dropped_count=visibility.dropped_count
            + visibility.dropped_reasons.get("invalid_id", 0),
            dropped_reasons=visibility.dropped_reasons,
            latency_ms=timer.latency,
            flags=flags,
        )
        self._audit_stage(result, qhash, outcome, len(shown))
        return result

    # ------------------------------------------------------------------ stages

    def _validate(self, raw: Mapping[str, object], run_id: str) -> tuple[SearchRequest, str]:
        """Privacy guard on the incoming mapping, then validation and sanitising."""
        data = self.guard.strip_fields(
            dict(raw) if isinstance(raw, Mapping) else {}, "search_request"
        )
        try:
            request = validate_search_request(
                data,
                int(self.settings.get("validation.max_query_length")),
                int(self.settings.get("validation.max_page")),
                list(self.settings.get("validation.allowed_methods")),
                str(self.settings.get("search.default_method")),
            )
            clean_query = sanitise_query(request.query)
            if not clean_query:
                raise ValidationError("query", "contains no searchable text after cleaning")
        except ValidationError as exc:
            self.audit.log_event(
                "request_rejected",
                run_id=run_id,
                field=exc.field,
                reason=exc.message,
                provider_called=False,
            )
            raise
        return request, clean_query

    def _lexical_stage(self, method: str, query: str) -> list[int]:
        """Lexical ids for A, B and D (D uses the configured stream). C has none."""
        if method not in ("A", "B", "D"):
            return []
        stream = (
            method
            if method in ("A", "B")
            else str(self.settings.get("search.hybrid_lexical_stream"))
        )
        return self.lexical.search(stream, query, self.depth)

    def _semantic_stage(self, method: str, query: str) -> SemanticOutcome:
        """Semantic hits under the time budget, or a fallback reason (C and D only)."""
        outcome = SemanticOutcome(hits=[])
        if method not in ("C", "D"):
            return outcome
        if not self.ai_enabled:
            outcome.reason = REASON_AI_DISABLED
        elif self.provider is None:
            outcome.reason = REASON_NO_PROVIDER
        elif self.store is None or len(self.store) == 0:
            outcome.reason = REASON_INDEX_EMPTY
        else:
            future = self._executor.submit(self._semantic_call, query)
            try:
                outcome.hits = future.result(timeout=self.timeout_s)
                outcome.model_version = self.store.model_version
            except concurrent.futures.TimeoutError:
                future.cancel()
                outcome.reason = REASON_TIMEOUT
            except (ProviderError, StaleIndexError) as exc:
                outcome.reason = exc.reason_code
        return outcome

    def _visibility_stage(
        self, fused: list[FusedItem], similarity: dict[int, float], request: SearchRequest
    ) -> tuple[list[FusedItem], VisibilityResult, list[str]]:
        """Apply the visibility rules to the whole fused list (every method)."""
        visibility = self.validator.filter(
            [item.biblionumber for item in fused], request.branch, request.itype
        )
        visible = set(visibility.visible_ids)
        flags: list[str] = []
        semantic_dropped = [b for b in visibility.dropped_ids if b in similarity]
        if semantic_dropped or visibility.dropped_reasons.get("invalid_id"):
            flags.append("ai_output_blocked_by_rule")
        return [item for item in fused if item.biblionumber in visible], visibility, flags

    def _action(self, method: str, source: str, band: str | None, review: str | None) -> str:
        """Display action per method: D applies the uncertainty rule, C shows all, A/B exact."""
        if method == "D":
            return display_action(source, band, review)
        if method == "C" and source == "semantic":
            return ACTION_SHOW_TENTATIVE
        return ACTION_SHOW_EXACT

    def _display_stage(
        self, fused: list[FusedItem], similarity: dict[int, float], method: str, qhash: str
    ) -> tuple[list[_Shown], list[CandidateRow], int]:
        """Uncertainty bands, labels, and which candidates are stored or pending."""
        reviews = self.sidecar.review_outcomes_for_hash(qhash) if method == "D" else {}
        shown: list[_Shown] = []
        to_store: list[CandidateRow] = []
        pending = 0
        for rank, item in enumerate(fused, start=1):
            sim = similarity.get(item.biblionumber)
            band = uncertainty_band(sim, self.high, self.low) if sim is not None else None
            action = self._action(method, item.source, band, reviews.get(item.biblionumber))
            if action == ACTION_DROP:
                continue
            rounded = round(sim, 6) if sim is not None else None
            to_store.append(CandidateRow(item.biblionumber, rank, item.source, rounded, band))
            if action == ACTION_PENDING_REVIEW:
                pending += 1
            else:
                shown.append(_Shown(item, _LABELS[action], band, rounded))
        return shown, to_store, pending

    def _store_stage(
        self,
        run_id: str,
        qhash: str,
        method: str,
        status: str,
        outcome: SemanticOutcome,
        to_store: list[CandidateRow],
        flags: list[str],
    ) -> dict[int, str]:
        """Store the run and candidates. A sidecar failure never breaks the search."""
        try:
            return self.sidecar.insert_run(
                run_id,
                qhash,
                method,
                status,
                outcome.model_version,
                int(self.settings.get("retention.search_days")),
                to_store,
            )
        except Exception as exc:  # noqa: BLE001 - any storage failure must not break search
            logger.error("sidecar write failed: %s", type(exc).__name__)
            flags.append("sidecar_write_failed")
            return {}

    def _page(
        self, shown: list[_Shown], page: int, candidate_ids: dict[int, str]
    ) -> list[ResultItem]:
        """One page of display items with titles from the catalog."""
        start = (page - 1) * self.page_size
        entries = shown[start : start + self.page_size]
        records = self.catalog.get_records([e.item.biblionumber for e in entries])
        items = []
        for position, entry in enumerate(entries, start=start + 1):
            record = records.get(entry.item.biblionumber, {})
            items.append(
                ResultItem(
                    biblionumber=entry.item.biblionumber,
                    title=str(record.get("title", "")),
                    author=str(record.get("author") or ""),
                    rank=position,
                    source=entry.item.source,
                    label=entry.label,
                    similarity=entry.similarity,
                    band=entry.band,
                    candidate_id=candidate_ids.get(entry.item.biblionumber),
                )
            )
        return items

    def _audit_stage(
        self, result: SearchResult, qhash: str, outcome: SemanticOutcome, shown_count: int
    ) -> None:
        """One audit line: no raw query, no identity, no keys."""
        sims = [s for _, s in outcome.hits]
        bands = [uncertainty_band(s, self.high, self.low) for s in sims]
        self.audit.log_search(
            {
                "run_id": result.run_id,
                "query_hash": qhash,
                "method": result.method,
                "status": result.status,
                "model_version": result.model_version,
                "index_built_at": result.index_built_at,
                "lexical_count": result.lexical_count,
                "semantic_count": result.semantic_count,
                "fused_count": result.fused_count,
                "dropped_count": result.dropped_count,
                "dropped_reasons": result.dropped_reasons,
                "shown_count": shown_count,
                "pending_review": result.pending_review,
                "fallback_used": result.fallback_used,
                "fallback_reason": result.fallback_reason,
                "latency_ms": result.latency_ms,
                "similarity_summary": {
                    "max": round(max(sims), 4) if sims else None,
                    "min": round(min(sims), 4) if sims else None,
                    "count_high": bands.count("high"),
                    "count_medium": bands.count("medium"),
                },
                "flags": result.flags,
            }
        )

    def close(self) -> None:
        """Stop the worker threads."""
        self._executor.shutdown(wait=False, cancel_futures=True)
