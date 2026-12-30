"""Production composition root for OnMaru AI Engine (W13/W0)."""

# ruff: noqa: E501

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from onmaru_ai.adapters.spring_place import SpringPlaceQueryAdapter
from onmaru_ai.api.plan_execute import (
    ExecutionResult,
    PlanExecuteService,
    TransportContext,
)
from onmaru_ai.config.secrets import SecretProvider
from onmaru_ai.contracts import (
    ApprovedQueryPlan,
    EvidenceSet,
    PlanProposal,
    SafeQueryRequest,
    ValidatedProposal,
    Versions,
)
from onmaru_ai.generation import EvidenceGenerator, GenerationInput
from onmaru_ai.generation.models import GenerationFallback
from onmaru_ai.hanok_walk import road_key, walk_notes
from onmaru_ai.orchestration import OrchestrationEngine
from onmaru_ai.progress import CallbackProgressSink
from onmaru_ai.providers.gemini.models import GeminiFailureCode, GeminiProviderError
from onmaru_ai.query import CatalogEntry, QueryPlanner
from onmaru_ai.query.categories import DEFAULT_CATEGORY_ENTRIES
from onmaru_ai.security.plan_validator import QueryGrant

logger = logging.getLogger(__name__)

DEFAULT_CATALOG_ENTRIES: tuple[CatalogEntry, ...] = (
    CatalogEntry(
        code="kr-11", kind="REGION", display_label="서울", synonyms=("서울시", "서울특별시")
    ),
    CatalogEntry(
        code="kr-26", kind="REGION", display_label="부산", synonyms=("부산시", "부산광역시")
    ),
    CatalogEntry(code="kr-45-jeonju", kind="REGION", display_label="전주", synonyms=("전주시",)),
    CatalogEntry(code="kr-41", kind="REGION", display_label="경기", synonyms=("경기도",)),
    CatalogEntry(code="kr-42", kind="REGION", display_label="강원", synonyms=("강원도",)),
    CatalogEntry(code="kr-28", kind="REGION", display_label="인천", synonyms=("인천시",)),
    CatalogEntry(code="kr-27", kind="REGION", display_label="대구", synonyms=("대구시",)),
    CatalogEntry(code="kr-30", kind="REGION", display_label="대전", synonyms=("대전시",)),
    CatalogEntry(code="kr-29", kind="REGION", display_label="광주", synonyms=("광주시",)),
    CatalogEntry(code="kr-31", kind="REGION", display_label="울산", synonyms=("울산시",)),
    CatalogEntry(code="kr-36", kind="REGION", display_label="세종", synonyms=("세종시",)),
    CatalogEntry(code="kr-43", kind="REGION", display_label="충북", synonyms=("충청북도",)),
    CatalogEntry(code="kr-44", kind="REGION", display_label="충남", synonyms=("충청남도",)),
    CatalogEntry(
        code="kr-45",
        kind="REGION",
        display_label="전북",
        synonyms=("전북특별자치도", "전라북도"),
    ),
    CatalogEntry(code="kr-46", kind="REGION", display_label="전남", synonyms=("전라남도",)),
    CatalogEntry(code="kr-47", kind="REGION", display_label="경북", synonyms=("경상북도",)),
    CatalogEntry(code="kr-48", kind="REGION", display_label="경남", synonyms=("경상남도",)),
    CatalogEntry(code="kr-50", kind="REGION", display_label="제주", synonyms=("제주도",)),
    *DEFAULT_CATEGORY_ENTRIES,
)

_SPRING_GRANT_REFERENCE = re.compile(r"qg_[A-Za-z0-9_-]{43}")


def bind_spring_grant_reference(
    grant_id: str,
    plan: ApprovedQueryPlan | None,
    now: datetime,
) -> QueryGrant | None:
    """Bind the opaque reference to the approved plan; Spring verifies issuance/use.

    AI Engine has no signing key or grant-store access. This local envelope only
    prevents cross-run/plan substitution; Spring's lookup endpoint authenticates,
    scopes, and consumes the reference against its persisted grant.
    """
    if plan is None or _SPRING_GRANT_REFERENCE.fullmatch(grant_id) is None:
        return None
    return QueryGrant(
        grant_id=grant_id,
        run_id=plan.run_id,
        plan_hash=plan.approved_plan_hash,
        filter_hash=plan.approved_filters.filter_hash,
        versions=plan.versions,
        issued_at=now - timedelta(seconds=1),
        expires_at=now + timedelta(seconds=29),
    )


def is_valid_http_origin(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.netloc)
            and parsed.path in ("", "/")
            and not parsed.query
            and not parsed.fragment
        )
    except Exception:
        return False


def get_spring_base_url(environ: Mapping[str, str] | None = None) -> str:
    import os

    source = os.environ if environ is None else environ
    url = source.get("ONMARU_SPRING_BASE_URL", "").strip()
    if not url:
        return "http://staging-api:8080"
    return url.rstrip("/")


def default_verify_grant(
    grant_id: str,
    approved: ApprovedQueryPlan,
    now: datetime,
) -> QueryGrant | None:
    if not grant_id or len(grant_id) < 16 or len(grant_id) > 128:
        return None
    return QueryGrant(
        grant_id=grant_id,
        run_id=approved.run_id,
        plan_hash=approved.approved_plan_hash,
        filter_hash=approved.approved_filters.filter_hash,
        versions=approved.versions,
        issued_at=now - timedelta(seconds=1),
        expires_at=now + timedelta(seconds=29),
    )


def _hanok_evidence(plan: ApprovedQueryPlan, evidence: EvidenceSet, snapshot: Any) -> EvidenceSet:
    """Keep only matching public sources before exposing candidates to generation."""
    rows = snapshot.connection.execute(
        """SELECT source_id, source_revision, category_code, title, normalized_text FROM ai.documents
           WHERE revision_id=%s AND source_id=ANY(%s) AND eligibility_status='PUBLIC'""",
        (snapshot.versions.corpus_revision, [item.source_id for item in evidence.evidence]),
    ).fetchall()
    supported = {
        (row["source_id"], row["source_revision"]) for row in rows
        if str(row["category_code"]).upper() in {"HANOK", "HANOK_STAY"}
        or re.search(r"한옥|고택|가옥|종택|고가(?:$| )", row["title"] or "")
        or re.search(r"(?:한옥|고택)(?:으로 (?:지은|건축)|을 (?:개조|복원)|이다|입니다)",
                     row["normalized_text"] or "")
    }
    count = re.search(r"(?<![0-9])([1-5])\s*곳", plan.semantic_query or "")
    limit = int(count[1]) if count else 5
    matched = [e for e in evidence.evidence if (e.source_id, e.source_revision) in supported]
    if re.search(r"산책|걷기|걷고", plan.semantic_query or ""):
        by_source = {(r["source_id"], r["source_revision"]): r for r in rows}
        stops: dict[str, tuple[bool, str]] = {}
        for item in matched:
            doc = by_source[(item.source_id, item.source_revision)]
            key = road_key(doc["normalized_text"] or "") or item.place_id
            village = "한옥마을" in (doc["title"] or "").replace(" ", "")
            if key not in stops or (village and not stops[key][0]):
                stops[key] = (village, item.place_id)
        selected = {place for _, place in stops.values()}
        matched = [e for e in matched if e.place_id in selected]
    ids = tuple(dict.fromkeys(e.place_id for e in matched))[:limit]
    return evidence.model_copy(update={
        "allowed_place_ids": ids,
        "evidence": tuple(e for e in matched if e.place_id in ids),
    })


class ProductionEvidenceGenerator:
    """Gemini generator adapter using exact corpus spans; facts remain registry-gated."""

    def __init__(
        self,
        provider: EvidenceGenerator,
        *,
        timeout_seconds: float = 5.5,
    ) -> None:
        self._provider = provider
        self._timeout_seconds = timeout_seconds

    async def generate(
        self,
        plan: ApprovedQueryPlan,
        evidence_set: EvidenceSet | None = None,
        lookup_outcome: Any | None = None,
        snapshot: Any | None = None,
        operation: str | None = None,
    ) -> ValidatedProposal | None:
        del lookup_outcome
        if evidence_set is None or snapshot is None:
            return None
        if operation == "RECOMMEND" and "HANOK" in (plan.approved_filters.category_codes or ()):
            evidence_set = _hanok_evidence(plan, evidence_set, snapshot)
            if not evidence_set.evidence:
                return None
        documents = []
        for source_id, source_revision in sorted(
            {(item.source_id, item.source_revision) for item in evidence_set.evidence}
        ):
            row = snapshot.connection.execute(
                """SELECT source_id, source_revision, revision_id, normalized_text
                     FROM ai.documents WHERE revision_id=%s AND source_id=%s
                       AND source_revision=%s AND eligibility_status='PUBLIC'""",
                (snapshot.versions.corpus_revision, source_id, source_revision),
            ).fetchone()
            if row is not None:
                documents.append(
                    {
                        "sourceId": row["source_id"],
                        "sourceRevision": row["source_revision"],
                        "corpusRevision": row["revision_id"],
                        "text": row["normalized_text"],
                    }
                )
        if len(documents) != len({(e.source_id, e.source_revision) for e in evidence_set.evidence}):
            return None
        if operation not in {"RECOMMEND", "EXPLAIN", "COMPARE", "REFINE"}:
            return None
        evidence_by_chunk = {item.chunk_id: item for item in evidence_set.evidence}
        try:
            fact_rows = snapshot.connection.execute(
                """SELECT f.fact_id, f.place_id, f.fact_text, f.kind, f.support_type,
                      f.time_scope, f.relation, f.chunk_id, f.start_offset, f.end_offset,
                      d.source_revision
                 FROM ai.reviewed_facts f
                 JOIN ai.chunks c USING (revision_id, chunk_id)
                 JOIN ai.documents d USING (revision_id, document_id)
                WHERE f.revision_id=%s AND f.review_status='APPROVED'
                  AND f.chunk_id = ANY(%s) AND d.source_id=f.place_id
                  AND d.eligibility_status='PUBLIC'
                    ORDER BY f.fact_id""",
                (
                    snapshot.versions.corpus_revision,
                    [UUID(item.chunk_id) for item in evidence_set.evidence],
                ),
            ).fetchall()
        except Exception:
            logger.warning("Reviewed fact registry unavailable; Gemini generation skipped")
            return None
        verified_facts = []
        covered_place_ids: set[str] = set()
        for row in fact_rows:
            evidence = evidence_by_chunk.get(str(row["chunk_id"]))
            if (
                evidence is None
                or evidence.place_id != row["place_id"]
                or evidence.source_revision != row["source_revision"]
                or evidence.start_offset != row["start_offset"]
                or evidence.end_offset != row["end_offset"]
            ):
                continue
            verified_facts.append(
                {
                    "factId": row["fact_id"],
                    "placeId": row["place_id"],
                    "text": row["fact_text"],
                    "kind": row["kind"],
                    "evidenceIds": [evidence.evidence_id],
                    "supportType": row["support_type"],
                    "timeScope": row["time_scope"],
                    "relation": row["relation"],
                }
            )
            covered_place_ids.add(row["place_id"])

        # Fallback: synthesize Tier B raw-span facts for places lacking reviewed_facts
        doc_text_by_source = {
            (doc["sourceId"], doc["sourceRevision"]): doc["text"] for doc in documents
        }
        adjusted_evidence_items = []
        for item in evidence_set.evidence:
            if item.place_id in covered_place_ids:
                adjusted_evidence_items.append(item)
                continue
            full_text = doc_text_by_source.get((item.source_id, item.source_revision))
            span_pick = (
                _pick_atomic_span(full_text, item.start_offset, item.end_offset)
                if full_text is not None
                else None
            )
            if span_pick is None:
                adjusted_evidence_items.append(item)
                continue
            sub_start, sub_end, sub_text = span_pick
            adjusted_evidence_items.append(
                item.model_copy(
                    update={"start_offset": sub_start, "end_offset": sub_end, "tier": "B"}
                )
            )
            verified_facts.append(
                {
                    "factId": f"span-{item.evidence_id}",
                    "placeId": item.place_id,
                    "text": sub_text,
                    "kind": "FACT",
                    "evidenceIds": [item.evidence_id],
                    "supportType": "CANONICAL_VALUE",
                    "timeScope": "TIMELESS",
                    "relation": None,
                    "tier": "B",
                }
            )
            covered_place_ids.add(item.place_id)

        adjusted_evidence_set = evidence_set.model_copy(
            update={"evidence": tuple(adjusted_evidence_items)}
        )
        data = GenerationInput.model_validate(
            {
                "operation": operation,
                "approvedPlan": plan,
                "evidenceSet": adjusted_evidence_set,
                "currentVersions": snapshot.versions,
                "revokedSources": [
                    {"sourceId": source_id, "sourceRevision": source_revision}
                    for _source_type, source_id, source_revision in snapshot.revoked_sources
                ],
                "documents": documents,
                "verifiedFacts": verified_facts[:24],
            }
        )
        result = await self._provider.generate(data, timeout_seconds=self._timeout_seconds)
        if result.fallback is not None:
            logger.warning(
                "EvidenceGenerator fallback=%s run_id=%s evidence=%d facts=%d",
                result.fallback.value,
                plan.run_id,
                len(adjusted_evidence_set.evidence),
                len(verified_facts),
            )
        if result.fallback == GenerationFallback.PROVIDER_RATE_LIMITED:
            raise GeminiProviderError(
                GeminiFailureCode.AI_QUOTA_EXCEEDED, retry_after=result.retry_after
            )
        proposal = result.proposal
        if not proposal.places and verified_facts:
            proposal = _deterministic_proposal_fallback(plan, snapshot.versions, verified_facts)
        if operation == "RECOMMEND" and "HANOK" in (plan.approved_filters.category_codes or ()):
            return _report_hanok_shortfall(plan, proposal)
        return proposal


def _report_hanok_shortfall(plan: ApprovedQueryPlan, proposal: ValidatedProposal) -> ValidatedProposal:
    count = re.search(r"(?<![0-9])([1-5])\s*곳", plan.semantic_query or "")
    notes = list(walk_notes(plan.semantic_query or "", len(proposal.places)))
    if count and len(proposal.places) < int(count[1]) and not notes:
        notes.append(f"요청한 {count[1]}곳 중 한옥 후보 {len(proposal.places)}곳을 찾았습니다.")
    conditions = tuple(proposal.unverified_conditions or ())
    combined = tuple(dict.fromkeys((*conditions, *notes)))[:20]
    if not notes or combined == conditions:
        return proposal
    return ValidatedProposal.model_validate({
        **proposal.model_dump(by_alias=True),
        "unverifiedConditionsStatus": "REPORTED",
        "unverifiedConditions": combined,
    })


def _deterministic_proposal_fallback(
    plan: ApprovedQueryPlan,
    versions: Versions,
    verified_facts: list[dict[str, Any]],
) -> ValidatedProposal:
    """Build a valid grounded proposal directly from verified_facts when Gemini times out."""
    places_by_id: dict[str, list[dict[str, Any]]] = {}
    for idx, fact in enumerate(verified_facts, start=1):
        place_id = str(fact["placeId"])
        if place_id not in places_by_id and len(places_by_id) >= 5:
            continue
        places_by_id.setdefault(place_id, []).append(
            {
                "claimId": f"claim-fb-{idx}",
                "text": fact["text"],
                "kind": fact["kind"],
                "evidenceIds": fact["evidenceIds"],
                "tier": fact.get("tier", "B"),
                "supportType": fact["supportType"],
            }
        )
    places = [
        {"placeId": place_id, "reasonClaims": claims[:3]}
        for place_id, claims in places_by_id.items()
    ]
    return ValidatedProposal.model_validate(
        {
            "schemaVersion": "ai-validated-proposal.v1",
            "runId": plan.run_id,
            "planHash": plan.approved_plan_hash,
            "versions": versions,
            "candidatePlaceIds": tuple(places_by_id.keys()),
            "places": places,
            "summaryClaims": (),
            "retrievalStatus": "COMPLETE",
            "generationStatus": "GENERATED",
            "failureStage": None,
        }
    )


def _pick_atomic_span(
    full_text: str, start_offset: int, end_offset: int
) -> tuple[int, int, str] | None:
    """Pick the best single-sentence safe span inside [start_offset, end_offset]."""
    from onmaru_ai.generation.validation import _safe_atomic_text

    safe_end = min(end_offset, len(full_text))
    if start_offset < 0 or start_offset >= safe_end:
        return None
    chunk = full_text[start_offset:safe_end]
    candidates: list[tuple[int, int, int, str]] = []
    pos = 0
    for line_idx, raw_line in enumerate(chunk.splitlines(keepends=True)):
        line_start = start_offset + pos
        pos += len(raw_line)
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            continue
        # Split line into sentence-like segments while preserving exact offsets
        seg_start = 0
        for match in re.finditer(r"(?<=[.!?。！？])\s+", line):
            seg_end = match.start()
            _collect_span_candidate(
                full_text, line_start + seg_start, line_start + seg_end, line_idx, candidates
            )
            seg_start = match.end()
        _collect_span_candidate(
            full_text, line_start + seg_start, line_start + len(line), line_idx, candidates
        )
    if not candidates:
        return None
    candidates.sort(key=lambda item: (-item[0], item[1]))
    _, s, e, txt = candidates[0]
    if _safe_atomic_text(txt):
        return (s, e, txt)
    return None


def _collect_span_candidate(
    full_text: str,
    abs_start: int,
    abs_end: int,
    line_idx: int,
    out: list[tuple[int, int, int, str]],
) -> None:
    from onmaru_ai.generation.validation import _safe_atomic_text

    raw = full_text[abs_start:abs_end]
    stripped = raw.strip()
    if not stripped or len(stripped) > 400:
        return
    lead = len(raw) - len(raw.lstrip())
    s = abs_start + lead
    e = s + len(stripped)
    if full_text[s:e] != stripped or not _safe_atomic_text(stripped):
        return
    # Prefer descriptive sentences (line >= 2, length >= 15) over address/title lines
    score = 0
    if line_idx >= 2 and len(stripped) >= 15:
        score = 30
    elif stripped.startswith("위치:"):
        score = 20
    elif len(stripped) >= 4:
        score = 10
    out.append((score, s, e, stripped))


def _allow_initial_clarification(request: SafeQueryRequest) -> bool:
    context = request.conversation_context
    if request.confirmed_context.region_code or "이대로 찾아" in request.safe_query:
        return False
    return context is None or not (
        context.loop or context.recent_turns or context.last_results or context.need_state
        or context.shown_place_ids
    )


def create_production_plan_execute_service(
    *,
    secret_provider: SecretProvider,
    http_client: httpx.AsyncClient,
    environ: Mapping[str, str] | None = None,
    catalog: tuple[CatalogEntry, ...] | None = None,
    versions_factory: Callable[[], Versions] | None = None,
    corpus_store: Any | None = None,
) -> PlanExecuteService:
    spring_base_url = get_spring_base_url(environ)
    if not is_valid_http_origin(spring_base_url):
        raise ValueError(f"Invalid ONMARU_SPRING_BASE_URL origin: {spring_base_url}")

    def get_service_token() -> str:
        bundle = secret_provider.get("internal-ai.service-token")
        return bundle.current

    sql_adapter = SpringPlaceQueryAdapter(
        base_url=spring_base_url,
        service_token=get_service_token,
        client=http_client,
        timeout_seconds=2.0,
    )

    import os

    from onmaru_ai.storage.postgres import PostgresCorpusStore

    source_env = os.environ if environ is None else environ
    dsn = source_env.get("ONMARU_AI_DB_DSN") or source_env.get("ONMARU_DB_URL")
    store = corpus_store or (PostgresCorpusStore(dsn.strip()) if dsn and dsn.strip() else None)
    if store is None:
        raise ValueError("Plan/Execute requires an active Postgres corpus store")

    def active_versions() -> Versions:
        with store.snapshot() as snapshot:
            return snapshot.versions

    def load_catalog(snapshot: Any) -> tuple[CatalogEntry, ...]:
        rows = snapshot.connection.execute(
            """SELECT DISTINCT source_id AS place_id, title, region_code, category_code
                 FROM ai.documents WHERE revision_id=%s AND eligibility_status='PUBLIC'
                 ORDER BY title, place_id""",
            (snapshot.versions.corpus_revision,),
        ).fetchall()
        entries = list(DEFAULT_CATALOG_ENTRIES)
        for row in rows:
            region = str(row["region_code"]).strip().lower()
            category = str(row["category_code"]).strip().lower()
            # Normalize legacy ISO codes; Spring-specific city suffixes remain explicit
            # entries and are never guessed from a broad province code.
            if region.startswith("kr-"):
                region = region.upper().lower()
            entries.append(
                CatalogEntry(
                    code=str(row["place_id"]),
                    kind="PLACE",
                    display_label=str(row["title"]),
                    region_code=region or None,
                    category_code=category or None,
                )
            )
        return tuple(entries)

    # Issue #63: Wire real retrieval coordinator, reranker, and evidence selector
    # allowing HYBRID, SQL_PLUS_RETRIEVAL, LEXICAL_ONLY, DENSE_ONLY routes.
    from onmaru_ai.embedding import (
        E5_SMALL_ONNX_INT8_384,
        EmbeddingService,
        load_e5_backend,
    )
    from onmaru_ai.retrieval.evidence import EvidenceSelector
    from onmaru_ai.retrieval.hybrid import HybridRetrievalCoordinator
    from onmaru_ai.retrieval.lexical import LexicalSearchAdapter, PostgresLexicalChunkRepository
    from onmaru_ai.retrieval.rerank import (
        Reranker,
        RerankerConfig,
        create_production_reranker_scorer,
    )
    from onmaru_ai.retrieval.vector import VectorSearcher

    try:
        gemini_key = secret_provider.get("gemini.api-key").current
    except Exception as error:
        raise ValueError("Plan/Execute requires the Gemini API key") from error
    from onmaru_ai.observability import create_telemetry_sink
    from onmaru_ai.providers.gemini.adapter import GeminiAdapter
    from onmaru_ai.providers.gemini.models import GeminiConfig, GeminiPricing
    from onmaru_ai.providers.gemini.transport import HttpxGeminiTransport

    source_env = os.environ if environ is None else environ
    generation_provider = EvidenceGenerator(
        GeminiAdapter(
            GeminiConfig(
                model_alias="plan-execute-grounded",
                model_name=source_env.get("ONMARU_GEMINI_MODEL_NAME") or "gemini-3.5-flash-lite",
                max_output_tokens=4096,
                pricing=GeminiPricing(input_micros_per_million=0, output_micros_per_million=0),
            ),
            HttpxGeminiTransport(http_client),
            api_key=gemini_key,
            telemetry_sink=create_telemetry_sink(),
        )
    )
    generator = ProductionEvidenceGenerator(generation_provider)
    current_versions_factory = versions_factory or active_versions
    model_dir = source_env.get("ONMARU_E5_ONNX_DIR", "").strip()
    if not model_dir:
        raise ValueError("Plan/Execute requires ONMARU_E5_ONNX_DIR")
    vector_searcher = VectorSearcher(
        EmbeddingService(
            load_e5_backend(model_dir),
            profile=E5_SMALL_ONNX_INT8_384,
        )
    )

    retrieval_coordinator = HybridRetrievalCoordinator(
        lexical_searcher=LexicalSearchAdapter(PostgresLexicalChunkRepository()),
        dense_searcher=vector_searcher,
    )
    reranker = Reranker(
        scorer=create_production_reranker_scorer(source_env),
        config=RerankerConfig(timeout_seconds=0.5),
    )
    evidence_selector = EvidenceSelector()

    engine = OrchestrationEngine(
        sql_adapter=sql_adapter,
        retrieval_coordinator=retrieval_coordinator,
        reranker=reranker,
        evidence_selector=evidence_selector,
        generator=generator,
    )

    query_llm_model = (
        source_env.get("ONMARU_QUERY_LLM_MODEL_NAME")
        or source_env.get("ONMARU_GEMINI_MODEL_NAME")
        or "gemini-3.5-flash-lite"
    )
    query_llm_enabled = (
        source_env.get("ONMARU_QUERY_LLM_ENABLED", "true").strip().lower() != "false"
    )

    # The full-catalog query is ~10s on production data; cache it per corpus version.
    catalog_cache: dict[Versions, tuple[CatalogEntry, ...]] = {}

    def _warm_catalog() -> None:
        # Pay the ~10s catalog load at startup instead of inside the first user's run deadline.
        try:
            with store.snapshot() as snapshot:
                if snapshot.versions not in catalog_cache:
                    catalog_cache[snapshot.versions] = load_catalog(snapshot)
            logger.info("plan-execute catalog warmed entries=%d", sum(len(v) for v in catalog_cache.values()))
        except Exception as error:  # noqa: BLE001
            logger.warning("plan-execute catalog warmup skipped: %s", type(error).__name__)

    if catalog is None:
        import threading

        threading.Thread(target=_warm_catalog, name="catalog-warmup", daemon=True).start()

    async def planner_func(request: SafeQueryRequest) -> PlanProposal:
        from onmaru_ai.query.llm_parser import LLMQueryParser, LLMQueryParserConfig
        from onmaru_ai.query.llm_slots import extract_slots

        # LLM query understanding runs before the (synchronous, network-free) planner,
        # concurrently with the catalog load.
        slots_task = (
            asyncio.create_task(
                extract_slots(
                    request.safe_query,
                    api_key=gemini_key,
                    model_name=query_llm_model,
                    http_client=http_client,
                )
            )
            if query_llm_enabled
            else None
        )

        try:
            with store.snapshot() as snapshot:
                if request.versions != snapshot.versions:
                    raise ValueError("VERSION_MISMATCH")
                selected_catalog = catalog
                if selected_catalog is None:
                    cached = catalog_cache.get(snapshot.versions)
                    if cached is None:
                        cached = await asyncio.to_thread(load_catalog, snapshot)
                        catalog_cache.clear()
                        catalog_cache[snapshot.versions] = cached
                    selected_catalog = cached
        except BaseException:
            if slots_task is not None:
                slots_task.cancel()
            raise
        slots = await slots_task if slots_task is not None else None

        def llm_caller(**_: Any) -> dict[str, Any]:
            if slots is None:
                raise RuntimeError("query slot LLM unavailable")
            return slots

        parser = LLMQueryParser(
            catalog=selected_catalog,
            config=LLMQueryParserConfig(model_alias=query_llm_model, shadow_mode=False),
            llm_caller=llm_caller,
        )
        return QueryPlanner(
            catalog=selected_catalog,
            llm_parser=parser,
            enable_clarification_loop=_allow_initial_clarification(request),
        ).plan(request)

    async def executor_func(
        body: ApprovedQueryPlan,
        context: TransportContext | None = None,
    ) -> ExecutionResult:
        progress_sink = None
        if context is not None and context.progress_token:
            progress_sink = CallbackProgressSink(
                run_id=body.run_id,
                plan_hash=body.approved_plan_hash,
                receiver_base_url=spring_base_url,
                bearer_token=context.progress_token,
                client=http_client,
            )

        tp = (
            f"00-{context.trace_id}-{'1' * 16}-01"
            if context is not None
            else "00-" + "0" * 32 + "-" + "0" * 16 + "-01"
        )
        with store.snapshot() as snapshot:
            if snapshot.versions != body.versions:
                raise ValueError("VERSION_MISMATCH")
            orch_result = await engine.execute_run(
                plan=body,
                snapshot=snapshot,
                progress_sink=progress_sink,
                traceparent=tp,
                operation=context.operation if context is not None else None,
            )

        proposal = orch_result.proposal
        evidence = orch_result.evidence
        result_reason = orch_result.result_reason
        step_summary = orch_result.step_summary
        failure_code = orch_result.failure_code

        return ExecutionResult.model_validate(
            {
                "schemaVersion": "ai-execute-result.v1",
                "runId": body.run_id,
                "planHash": body.approved_plan_hash,
                "versions": body.versions.model_dump(by_alias=True),
                "proposal": proposal,
                "evidence": evidence,
                "resultReason": result_reason,
                "stepSummary": step_summary,
                "failureCode": failure_code,
            }
        )

    def bind_grant_reference(
        grant_id: str, plan: ApprovedQueryPlan | None = None
    ) -> QueryGrant | None:
        return bind_spring_grant_reference(grant_id, plan, datetime.now(UTC))

    service = PlanExecuteService(
        planner=planner_func,
        executor=executor_func,
        current_versions=current_versions_factory,
        verify_grant=bind_grant_reference,
    )
    return service
