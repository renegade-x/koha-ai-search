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
from kohasearch.rules.validation import ValidationError, validate_search_request
from kohasearch.rules.visibility import VisibilityValidator
from kohasearch.search.lexical import LexicalSearcher
from kohasearch.search.models import ResultItem, SearchResult
from kohasearch.search.rank_fusion import RankFusion
from kohasearch.sidecar.repositories import CandidateRow, SidecarRepository

logger = logging.getLogger("kohasearch.adapter")

REASON_AI_DISABLED = "ai_disabled"
REASON_STANDARD_ONLY = "standard_only_requested"
REASON_NO_PROVIDER = "provider_unavailable"
REASON_INDEX_EMPTY = "index_empty"
REASON_TIMEOUT = "timeout"
REASON_INVALID_OUTPUT = "malformed_response"


@dataclass
class SemanticOutcome:
    """What the semantic stage produced: hits, or a fallback reason."""

    hits: list[tuple[int, float]]
    reason: str | None = None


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
        """Run one search. Raises ValidationError for invalid input (nothing else escapes)."""
        started = time.perf_counter()
        latency: dict[str, float] = {}
        run_id = str(uuid.uuid4())

        # 1. Privacy guard on the incoming mapping, then validation (second layer).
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
        latency["validate_ms"] = round((time.perf_counter() - started) * 1000, 3)
        qhash = query_hash(clean_query, self._salt)
        method = "A" if request.standard_only else request.method

        # 2. Lexical stage (A, B and D; C is dense only).
        stage = time.perf_counter()
        lexical_stream = (
            method
            if method in ("A", "B")
            else str(self.settings.get("search.hybrid_lexical_stream"))
        )
        lexical_ids: list[int] = []
        if method in ("A", "B", "D"):
            lexical_ids = self.lexical.search(lexical_stream, clean_query, self.depth)
        latency["lexical_ms"] = round((time.perf_counter() - stage) * 1000, 3)

        # 3. Semantic stage under the time budget (C and D only).
        outcome = SemanticOutcome(hits=[])
        model_version: str | None = None
        stage = time.perf_counter()
        if method in ("C", "D"):
            if request.standard_only:
                outcome.reason = REASON_STANDARD_ONLY
            elif not self.ai_enabled:
                outcome.reason = REASON_AI_DISABLED
            elif self.provider is None:
                outcome.reason = REASON_NO_PROVIDER
            elif self.store is None or len(self.store) == 0:
                outcome.reason = REASON_INDEX_EMPTY
            else:
                future = self._executor.submit(self._semantic_call, clean_query)
                try:
                    outcome.hits = future.result(timeout=self.timeout_s)
                    model_version = self.store.model_version
                except concurrent.futures.TimeoutError:
                    future.cancel()
                    outcome.reason = REASON_TIMEOUT
                except ProviderError as exc:
                    outcome.reason = exc.reason_code
                except StaleIndexError as exc:
                    outcome.reason = exc.reason_code
        elif method in ("A", "B") and request.standard_only:
            outcome.reason = None
        latency["semantic_ms"] = round((time.perf_counter() - stage) * 1000, 3)

        # The patron's "standard search only" switch is a choice, not a fallback.
        fallback_used = outcome.reason is not None
        fallback_reason = outcome.reason
        if method == "C" and outcome.reason is not None:
            # Dense-only cannot run: fall back to the standard (A) lexical results.
            lexical_ids = self.lexical.search("A", clean_query, self.depth)

        # 4. Fusion.
        stage = time.perf_counter()
        similarity = dict(outcome.hits)
        semantic_ids = [bib for bib, _ in outcome.hits]
        fused = self.fusion.fuse(lexical_ids, semantic_ids)
        latency["fusion_ms"] = round((time.perf_counter() - stage) * 1000, 3)

        # 5. Visibility rules on the whole fused list (every method).
        stage = time.perf_counter()
        visibility = self.validator.filter(
            [item.biblionumber for item in fused], request.branch, request.itype
        )
        visible = set(visibility.visible_ids)
        fused = [item for item in fused if item.biblionumber in visible]
        latency["visibility_ms"] = round((time.perf_counter() - stage) * 1000, 3)
        flags: list[str] = []
        semantic_dropped = [b for b in visibility.dropped_ids if b in similarity]
        if semantic_dropped or visibility.dropped_reasons.get("invalid_id"):
            flags.append("ai_output_blocked_by_rule")

        # 6. Uncertainty rule and labels.
        stage = time.perf_counter()
        reviews = self.sidecar.review_outcomes_for_hash(qhash) if method == "D" else {}
        records = self.catalog.get_records([item.biblionumber for item in fused])
        shown: list[tuple[object, str, str | None, float | None]] = []
        to_store: list[CandidateRow] = []
        pending = 0
        for rank, item in enumerate(fused, start=1):
            sim = similarity.get(item.biblionumber)
            band = uncertainty_band(sim, self.high, self.low) if sim is not None else None
            if method == "D":
                action = display_action(item.source, band, reviews.get(item.biblionumber))
            elif method == "C":
                action = ACTION_SHOW_TENTATIVE if item.source == "semantic" else ACTION_SHOW_EXACT
            else:
                action = ACTION_SHOW_EXACT
            if action == ACTION_PENDING_REVIEW:
                pending += 1
            if action in (
                ACTION_SHOW_EXACT,
                ACTION_SHOW_TENTATIVE,
                ACTION_SHOW_REVIEWED,
                ACTION_PENDING_REVIEW,
            ):
                to_store.append(
                    CandidateRow(
                        item.biblionumber,
                        rank,
                        item.source,
                        round(sim, 6) if sim is not None else None,
                        band,
                    )
                )
            if action == ACTION_SHOW_EXACT:
                shown.append((item, LABEL_EXACT, band, sim))
            elif action == ACTION_SHOW_TENTATIVE:
                shown.append((item, LABEL_TENTATIVE, band, sim))
            elif action == ACTION_SHOW_REVIEWED:
                shown.append((item, LABEL_REVIEWED, band, sim))
        latency["rules_ms"] = round((time.perf_counter() - stage) * 1000, 3)

        # 7. Store the run and candidates (sidecar failure never breaks the search).
        status = "fallback" if fallback_used else ("empty" if not shown else "ok")
        candidate_ids: dict[int, str] = {}
        stage = time.perf_counter()
        try:
            candidate_ids = self.sidecar.insert_run(
                run_id,
                qhash,
                method,
                status,
                model_version,
                int(self.settings.get("retention.search_days")),
                to_store,
            )
        except Exception as exc:  # noqa: BLE001 - any storage failure must not break search
            logger.error("sidecar write failed: %s", type(exc).__name__)
            flags.append("sidecar_write_failed")
        latency["store_ms"] = round((time.perf_counter() - stage) * 1000, 3)

        # 8. Page of results.
        start_index = (request.page - 1) * self.page_size
        page = shown[start_index : start_index + self.page_size]
        items = []
        for position, (item, label, band, sim) in enumerate(page, start=start_index + 1):
            record = records.get(item.biblionumber, {})
            items.append(
                ResultItem(
                    biblionumber=item.biblionumber,
                    title=str(record.get("title", "")),
                    author=str(record.get("author") or ""),
                    rank=position,
                    source=item.source,
                    label=label,
                    similarity=round(sim, 6) if sim is not None else None,
                    band=band,
                    candidate_id=candidate_ids.get(item.biblionumber),
                )
            )
        latency["total_ms"] = round((time.perf_counter() - started) * 1000, 3)
        if not shown and status != "fallback":
            status = "empty"

        result = SearchResult(
            run_id=run_id,
            method=method,
            status=status,
            items=items,
            ranked_ids=[item.biblionumber for item in fused],
            shown_ids=[entry[0].biblionumber for entry in shown],
            pending_review=pending,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            model_version=model_version,
            index_built_at=self.store.built_at if self.store is not None else None,
            lexical_count=len(lexical_ids),
            semantic_count=len(semantic_ids),
            fused_count=len(fused),
            dropped_count=visibility.dropped_count
            + visibility.dropped_reasons.get("invalid_id", 0),
            dropped_reasons=visibility.dropped_reasons,
            latency_ms=latency,
            flags=flags,
        )

        # 9. Audit log (no raw query, no identity, no keys).
        sims = [s for _, s in outcome.hits]
        self.audit.log_search(
            {
                "run_id": run_id,
                "query_hash": qhash,
                "method": method,
                "status": status,
                "model_version": model_version,
                "index_built_at": result.index_built_at,
                "lexical_count": result.lexical_count,
                "semantic_count": result.semantic_count,
                "fused_count": result.fused_count,
                "dropped_count": result.dropped_count,
                "dropped_reasons": result.dropped_reasons,
                "shown_count": len(shown),
                "pending_review": pending,
                "fallback_used": fallback_used,
                "fallback_reason": fallback_reason,
                "latency_ms": latency,
                "similarity_summary": {
                    "max": round(max(sims), 4) if sims else None,
                    "min": round(min(sims), 4) if sims else None,
                    "count_high": sum(
                        1 for s in sims if uncertainty_band(s, self.high, self.low) == "high"
                    ),
                    "count_medium": sum(
                        1 for s in sims if uncertainty_band(s, self.high, self.low) == "medium"
                    ),
                },
                "flags": flags,
            }
        )
        return result

    def close(self) -> None:
        """Stop the worker threads."""
        self._executor.shutdown(wait=False, cancel_futures=True)
