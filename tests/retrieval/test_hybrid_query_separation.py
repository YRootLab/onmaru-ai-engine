"""Unit tests for query separation, preference relaxation, and rerank bonus (Issue #132)."""

from __future__ import annotations

from unittest.mock import MagicMock

from onmaru_ai.contracts.models import (
    ApprovedQueryPlan,
    Candidate,
    CandidateSet,
    SafeQueryRequest,
)
from onmaru_ai.query.interpretation import interpret
from onmaru_ai.query.planner import retrieval_mode
from onmaru_ai.retrieval.hybrid import HybridRetrievalCoordinator, HybridSearchRequest
from onmaru_ai.retrieval.rerank import rerank_candidates
from onmaru_ai.storage.postgres import CorpusSnapshot


def _sample_plan(
    mode: str = "HYBRID",
    semantic_query: str = "서울 종로구 조용한 한옥 카페",
) -> ApprovedQueryPlan:
    return ApprovedQueryPlan.model_validate(
        {
            "schemaVersion": "ai-approved-plan.v1",
            "planVersion": "ai-query-plan.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "approvedPlanHash": "sha256:" + "a" * 64,
            "approvedRoute": mode if mode != "NONE" else "SQL_ONLY",
            "approvedRetrievalMode": mode,
            "approvedFilters": {
                "filterHash": "sha256:" + "a" * 64,
                "publicOnly": True,
                "placeIds": None,
                "regionCodes": ["KR-11"],
                "categoryCodes": ["HANOK_CAFE"],
                "pinnedPlaceIds": [],
                "excludedPlaceIds": ["p-excluded-999"],
            },
            "approvedCanonicalFields": ["PUBLIC_ADDRESS"] if mode == "SQL_PLUS_RETRIEVAL" else [],
            "semanticQuery": semantic_query,
            "versions": {
                "corpusRevision": "corpus-1",
                "configHash": "sha256:" + "a" * 64,
                "questionDictionaryVersion": "questions-1",
                "sourceRevocationSequence": 7,
            },
            "queryGrantId": "grant-1" if mode == "SQL_PLUS_RETRIEVAL" else None,
        }
    )


def test_bm25_receives_keywords_and_dense_receives_rewritten_query() -> None:
    mock_lexical = MagicMock()
    mock_dense = MagicMock()

    plan = _sample_plan(mode="HYBRID")

    cand = Candidate.model_validate(
        {
            "chunkId": "chunk-1",
            "placeId": "place-1",
            "sourceId": "s-1",
            "sourceRevision": "r-1",
            "rank": 1,
            "score": 0.9,
            "exclusionReason": None,
        }
    )
    mock_cand_set = CandidateSet.model_validate(
        {
            "schemaVersion": "ai-candidate-set.v1",
            "runId": plan.run_id,
            "planHash": plan.approved_plan_hash,
            "versions": plan.versions,
            "stage": "LEXICAL",
            "candidates": (cand,),
            "retrievalStatus": "COMPLETE",
            "latencyMs": 5,
        }
    )
    mock_lexical.search.return_value = mock_cand_set
    mock_dense.search.return_value = (cand,)

    coordinator = HybridRetrievalCoordinator(
        lexical_searcher=mock_lexical,
        dense_searcher=mock_dense,
    )

    snapshot = MagicMock(spec=CorpusSnapshot)
    snapshot.versions = plan.versions
    snapshot.revoked_places = frozenset()
    snapshot.revoked_sources = frozenset()
    snapshot.connection = None

    keywords = ("서울", "종로구", "한옥카페")
    rewritten_query = "서울 종로구의 조용하고 고즈넉한 한옥 카페"

    req = HybridSearchRequest(
        plan=plan,
        keywords=keywords,
        rewritten_query=rewritten_query,
    )

    coordinator.execute(req, snapshot)

    # Acceptance criterion: BM25 input is keywords list/joined string
    lexical_call_args = mock_lexical.search.call_args[0]
    lexical_req = lexical_call_args[0]
    assert lexical_req.query == "서울 종로구 한옥카페"

    # Dense input receives rewritten query with e5 'query: ' prefix
    dense_call_args = mock_dense.search.call_args[0]
    assert dense_call_args[1] == f"query: {rewritten_query}"


def test_query_with_preferences_never_uses_bm25_only() -> None:
    # A query with single concept without preference may use LEXICAL_ONLY
    raw_req = SafeQueryRequest.model_validate(
        {
            "schemaVersion": "ai-safe-query.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "safeQuery": "경복궁",
            "confirmedContext": {
                "regionCode": None,
                "pinnedPlaceIds": [],
                "excludedPlaceIds": [],
                "lastConfirmedPlaceIds": [],
            },
            "authorityBounds": {
                "filters": {
                    "filterHash": "sha256:" + "a" * 64,
                    "publicOnly": True,
                    "placeIds": None,
                    "regionCodes": None,
                    "categoryCodes": None,
                    "pinnedPlaceIds": [],
                    "excludedPlaceIds": [],
                },
                "allowedCanonicalFields": ["PUBLIC_ADDRESS"],
            },
            "versions": {
                "corpusRevision": "corpus-1",
                "configHash": "sha256:" + "a" * 64,
                "questionDictionaryVersion": "questions-1",
                "sourceRevocationSequence": 7,
            },
            "limits": {
                "bm25K": 20,
                "vectorK": 20,
                "rerankK": 30,
                "evidenceK": 12,
                "maxPlaces": 5,
            },
        }
    )
    from onmaru_ai.query.dictionary import CatalogEntry

    catalog = (
        CatalogEntry(
            code="p-gbg",
            kind="PLACE",
            display_label="경복궁",
        ),
    )
    frame = interpret(raw_req, catalog=catalog)
    assert retrieval_mode(frame, has_preferences=False) == "LEXICAL_ONLY"

    # With preferences (e.g. vibe/who/mood), mode MUST BE HYBRID, never LEXICAL_ONLY
    mode_with_pref = retrieval_mode(frame, has_preferences=True)
    assert mode_with_pref == "HYBRID"


def test_relaxation_re_search_preserves_mandatory_constraints() -> None:
    mock_lexical = MagicMock()
    mock_dense = MagicMock()

    plan = _sample_plan(mode="HYBRID")

    cand_valid = Candidate.model_validate(
        {
            "chunkId": "chunk-1",
            "placeId": "place-valid-1",
            "sourceId": "s-1",
            "sourceRevision": "r-1",
            "rank": 1,
            "score": 0.8,
            "exclusionReason": None,
        }
    )
    empty_cand_set = CandidateSet.model_validate(
        {
            "schemaVersion": "ai-candidate-set.v1",
            "runId": plan.run_id,
            "planHash": plan.approved_plan_hash,
            "versions": plan.versions,
            "stage": "LEXICAL",
            "candidates": (),
            "retrievalStatus": "NO_EVIDENCE",
            "latencyMs": 5,
        }
    )
    relaxed_cand_set = CandidateSet.model_validate(
        {
            "schemaVersion": "ai-candidate-set.v1",
            "runId": plan.run_id,
            "planHash": plan.approved_plan_hash,
            "versions": plan.versions,
            "stage": "LEXICAL",
            "candidates": (cand_valid,),
            "retrievalStatus": "COMPLETE",
            "latencyMs": 5,
        }
    )

    # First attempt: empty. Second attempt (relaxed): returns cand_valid
    mock_lexical.search.side_effect = [empty_cand_set, relaxed_cand_set]
    mock_dense.search.side_effect = [(), (cand_valid,)]

    coordinator = HybridRetrievalCoordinator(
        lexical_searcher=mock_lexical,
        dense_searcher=mock_dense,
    )

    snapshot = MagicMock(spec=CorpusSnapshot)
    snapshot.versions = plan.versions
    snapshot.revoked_places = frozenset()
    snapshot.revoked_sources = frozenset()
    snapshot.connection = None

    req = HybridSearchRequest(
        plan=plan,
        keywords=("서울", "종로구", "한옥카페"),
        preference_tags=("QUIET", "COZY"),
        allow_relaxation=True,
    )

    res = coordinator.execute(req, snapshot)

    # Acceptance criterion: Relaxation succeeds and mandatory filters are strictly preserved
    assert len(res.candidates) == 1
    assert res.candidates[0].place_id == "place-valid-1"
    # Mandatory excluded place is never included
    assert "p-excluded-999" not in {c.place_id for c in res.candidates}


def test_reranker_applies_preference_tag_bonus() -> None:
    cands = [
        {
            "chunk_id": "c-1",
            "place_id": "p-1",
            "score": 0.5,
            "chunk_text": "도심 속 평범한 빌딩입니다.",
        },
        {
            "chunk_id": "c-2",
            "place_id": "p-2",
            "score": 0.5,
            "chunk_text": "고즈넉하고 조용한 정원이 있어 차분하게 쉴 수 있는 한옥입니다.",
        },
    ]

    # Without preference tags, order is preserved by chunk_id tie-breaker
    default_reranked = rerank_candidates("한옥", cands, scorer=lambda q, c: [0.5, 0.5])
    assert default_reranked[0]["chunk_id"] == "c-1"

    # With preference tag 'QUIET', c-2 matches '고즈넉', '조용' and receives bonus score
    boosted_reranked = rerank_candidates(
        "한옥",
        cands,
        scorer=lambda q, c: [0.5, 0.5],
        preference_tags=("QUIET",),
    )
    # Acceptance criterion: c-2 is boosted to rank 1 due to preference tag match
    assert boosted_reranked[0]["chunk_id"] == "c-2"
    assert boosted_reranked[0]["score"] > 0.5


def test_empty_hanok_search_never_retries_without_category() -> None:
    plan = _sample_plan()
    lexical, dense = MagicMock(), MagicMock()
    lexical.search.return_value = CandidateSet.model_validate({
        "schemaVersion": "ai-candidate-set.v1", "runId": plan.run_id,
        "planHash": plan.approved_plan_hash, "versions": plan.versions,
        "stage": "LEXICAL", "candidates": (), "retrievalStatus": "NO_EVIDENCE",
        "latencyMs": 1,
    })
    dense.search.return_value = ()
    snapshot = MagicMock(spec=CorpusSnapshot)
    snapshot.versions = plan.versions
    snapshot.connection = None
    snapshot.revoked_places = snapshot.revoked_sources = frozenset()
    result = HybridRetrievalCoordinator(
        lexical_searcher=lexical, dense_searcher=dense,
    ).execute(HybridSearchRequest(plan=plan), snapshot)
    assert result.retrieval_status == "NO_EVIDENCE"
    lexical.search.assert_called_once()
    dense.search.assert_called_once()


def test_seoul_walk_excludes_stays_cafes_and_unrelated_historic_sites() -> None:
    from onmaru_ai.retrieval.hybrid import _search_categories, _walk_destination

    plan = _sample_plan(semantic_query="비오는날 조용한 한옥 산책하고싶어 서울쪽이면 좋아.")
    filters = plan.approved_filters.model_copy(
        update={"category_codes": ("HANOK", "HISTORIC_SITE")})
    assert _search_categories(plan.model_copy(update={"approved_filters": filters})) == (
        "HANOK", "HISTORIC_SITE",
    )
    assert _search_categories(_sample_plan()) == ("HANOK_CAFE",)
    for title in ("북촌한옥마을", "남산골한옥마을", "은평 한옥마을"):
        assert _walk_destination(title, "HISTORIC_SITE", "kr-11", {"KR-11"})
    assert not _walk_destination("전주한옥마을", "HISTORIC_SITE", "KR-45", {"KR-11"})
    assert not _walk_destination("경복궁", "HISTORIC_SITE", "KR-11", {"KR-11"})
    assert not _walk_destination("북촌한옥마을 카페", "HANOK_CAFE", "KR-11", {"KR-11"})
    assert not _walk_destination("북촌 고택", "HANOK_STAY", "KR-11", {"KR-11"})
