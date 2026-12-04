"""Unit tests for Grounding Tier B raw chunk span selection and claim policy (Issue #130)."""

from __future__ import annotations

from unittest.mock import MagicMock

from onmaru_ai.contracts.models import (
    ApprovedQueryPlan,
    CandidateSet,
    Evidence,
    EvidenceSet,
    Versions,
)
from onmaru_ai.contracts.vocabulary import ClaimKind
from onmaru_ai.generation.models import (
    GenerationInput,
    ModelProposal,
    SourceDocument,
    VerifiedFact,
)
from onmaru_ai.generation.validation import validate_output
from onmaru_ai.retrieval.evidence import EvidenceSelector
from onmaru_ai.storage.postgres import CorpusSnapshot
from scripts.report_description_coverage import analyze_catalog_items


def test_tier_b_evidence_selection_from_valid_chunk_spans() -> None:
    selector = EvidenceSelector()

    # Mock DB cursor: reviewed_facts empty, but chunks query returns matching row
    mock_conn = MagicMock()
    mock_cursor = MagicMock()

    norm_text = "이 곳은 전통 한옥으로 고즈넉한 정원과 차를 즐길 수 있는 공간입니다."
    start_offset = 4
    end_offset = 32
    chunk_text = norm_text[start_offset:end_offset]

    # First call: reviewed_facts (empty)
    # Second call: chunks JOIN documents (valid chunk span)
    mock_cursor.fetchall.side_effect = [
        [],  # reviewed_facts query
        [    # chunks query
            {
                "start_offset": start_offset,
                "end_offset": end_offset,
                "chunk_text": chunk_text,
                "normalized_text": norm_text,
            }
        ],
    ]
    mock_conn.execute.return_value = mock_cursor

    mock_versions = Versions.model_validate(
        {
            "corpusRevision": "corpus-1",
            "configHash": "sha256:" + "a" * 64,
            "questionDictionaryVersion": "questions-1",
            "sourceRevocationSequence": 7,
        }
    )

    snapshot = MagicMock(spec=CorpusSnapshot)
    snapshot.connection = mock_conn
    snapshot.versions = mock_versions
    snapshot.revoked_places = frozenset()
    snapshot.revoked_sources = frozenset()

    cand_set = CandidateSet.model_validate(
        {
            "schemaVersion": "ai-candidate-set.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "planHash": "sha256:" + "a" * 64,
            "versions": {
                "corpusRevision": "corpus-1",
                "configHash": "sha256:" + "a" * 64,
                "questionDictionaryVersion": "questions-1",
                "sourceRevocationSequence": 7,
            },
            "stage": "RERANK",
            "retrievalStatus": "COMPLETE",
            "latencyMs": 10,
            "candidates": [
                {
                    "chunkId": "chunk-b-1",
                    "placeId": "p-100",
                    "sourceId": "s-100",
                    "sourceRevision": "rev-1",
                    "rank": 1,
                    "score": 0.85,
                    "exclusionReason": None,
                }
            ],
        }
    )

    ranked_cands = [
        {
            "place_id": "p-100",
            "chunk_id": "chunk-b-1",
            "source_id": "s-100",
            "source_revision": "rev-1",
            "corpus_place_uuid": "p-100",
        }
    ]

    ev_set = selector.select_evidence(cand_set, ranked_cands, snapshot=snapshot)

    assert "p-100" in ev_set.allowed_place_ids
    assert len(ev_set.evidence) == 1
    ev = ev_set.evidence[0]
    assert ev.tier == "B"
    assert ev.start_offset == start_offset
    assert ev.end_offset == end_offset


def test_tier_b_offset_mismatch_falls_back_to_tier_a() -> None:
    selector = EvidenceSelector()

    mock_conn = MagicMock()
    mock_cursor = MagicMock()

    norm_text = "이 곳은 유서 깊은 전통 한옥입니다."
    # Corrupted offsets that do not match chunk_text
    mock_cursor.fetchall.side_effect = [
        [],  # reviewed_facts query
        [    # chunks query with mismatched offset
            {
                "start_offset": 0,
                "end_offset": 5,
                "chunk_text": "완전히 다른 텍스트입니다",
                "normalized_text": norm_text,
            }
        ],
    ]
    mock_conn.execute.return_value = mock_cursor

    mock_versions = Versions.model_validate(
        {
            "corpusRevision": "corpus-1",
            "configHash": "sha256:" + "a" * 64,
            "questionDictionaryVersion": "questions-1",
            "sourceRevocationSequence": 7,
        }
    )

    snapshot = MagicMock(spec=CorpusSnapshot)
    snapshot.connection = mock_conn
    snapshot.versions = mock_versions
    snapshot.revoked_places = frozenset()
    snapshot.revoked_sources = frozenset()

    cand_set = CandidateSet.model_validate(
        {
            "schemaVersion": "ai-candidate-set.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "planHash": "sha256:" + "a" * 64,
            "versions": {
                "corpusRevision": "corpus-1",
                "configHash": "sha256:" + "a" * 64,
                "questionDictionaryVersion": "questions-1",
                "sourceRevocationSequence": 7,
            },
            "stage": "RERANK",
            "retrievalStatus": "COMPLETE",
            "latencyMs": 10,
            "candidates": [
                {
                    "chunkId": "chunk-b-2",
                    "placeId": "p-200",
                    "sourceId": "s-200",
                    "sourceRevision": "rev-1",
                    "rank": 1,
                    "score": 0.85,
                    "exclusionReason": None,
                }
            ],
        }
    )

    ranked_cands = [
        {
            "place_id": "p-200",
            "chunk_id": "chunk-b-2",
            "source_id": "s-200",
            "source_revision": "rev-1",
            "corpus_place_uuid": "p-200",
        }
    ]

    ev_set = selector.select_evidence(cand_set, ranked_cands, snapshot=snapshot)

    # Acceptance criterion: Mismatched chunk span falls back to Tier A
    assert "p-200" in ev_set.allowed_place_ids
    assert len(ev_set.evidence) == 1
    ev = ev_set.evidence[0]
    assert ev.tier == "A"
    assert ev.start_offset == 0
    assert ev.end_offset == 1


def test_tier_b_select_for_places_sql_fallback() -> None:
    selector = EvidenceSelector()

    norm_text = "전통 차와 한옥 숙박 체험을 제공하는 문화 공간입니다."
    start_offset = 0
    end_offset = len(norm_text)
    chunk_text = norm_text

    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.fetchall.side_effect = [
        [],  # reviewed_facts (empty)
        [    # chunks query (valid Tier B chunk)
            {
                "chunk_id": "chunk-sql-b",
                "place_id": "p-300",
                "start_offset": start_offset,
                "end_offset": end_offset,
                "chunk_text": chunk_text,
                "corpus_place_uuid": "p-300",
                "source_id": "s-300",
                "source_revision": "rev-1",
                "source_type": "TOUR_API",
                "region_code": "KR-11",
                "category_code": "HANOK",
                "eligibility_status": "PUBLIC",
                "normalized_text": norm_text,
            }
        ],
    ]
    mock_conn.execute.return_value = mock_cursor

    mock_versions = Versions.model_validate(
        {
            "corpusRevision": "corpus-1",
            "configHash": "sha256:" + "a" * 64,
            "questionDictionaryVersion": "questions-1",
            "sourceRevocationSequence": 7,
        }
    )

    snapshot = MagicMock(spec=CorpusSnapshot)
    snapshot.connection = mock_conn
    snapshot.versions = mock_versions
    snapshot.revoked_places = frozenset()
    snapshot.revoked_sources = frozenset()

    plan = ApprovedQueryPlan.model_validate(
        {
            "schemaVersion": "ai-approved-plan.v1",
            "planVersion": "ai-query-plan.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "approvedPlanHash": "sha256:" + "a" * 64,
            "approvedRoute": "SQL_PLUS_RETRIEVAL",
            "approvedRetrievalMode": "HYBRID",
            "approvedFilters": {
                "filterHash": "sha256:" + "a" * 64,
                "publicOnly": True,
                "placeIds": None,
                "regionCodes": None,
                "categoryCodes": None,
                "pinnedPlaceIds": [],
                "excludedPlaceIds": [],
            },
            "approvedCanonicalFields": ["PUBLIC_ADDRESS"],
            "semanticQuery": "전통 차 한옥",
            "versions": {
                "corpusRevision": "corpus-1",
                "configHash": "sha256:" + "a" * 64,
                "questionDictionaryVersion": "questions-1",
                "sourceRevocationSequence": 7,
            },
            "queryGrantId": "grant-123",
        }
    )

    ev_set = selector.select_for_places(plan, ["p-300"], snapshot=snapshot)
    assert len(ev_set.evidence) == 1
    assert ev_set.evidence[0].tier == "B"
    assert ev_set.evidence[0].chunk_id == "chunk-sql-b"


def test_tier_b_claim_allowance_policy() -> None:
    # Set up Tier B evidence
    ev = Evidence.model_validate(
        {
            "evidenceId": "ev-b-1",
            "chunkId": "chunk-b-1",
            "placeId": "p-b",
            "sourceId": "s-b",
            "sourceRevision": "r-b",
            "startOffset": 0,
            "endOffset": 30,
            "tier": "B",
        }
    )
    ev_set = EvidenceSet.model_validate(
        {
            "schemaVersion": "ai-evidence-set.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "planHash": "sha256:" + "a" * 64,
            "versions": {
                "corpusRevision": "corpus-1",
                "configHash": "sha256:" + "a" * 64,
                "questionDictionaryVersion": "questions-1",
                "sourceRevocationSequence": 7,
            },
            "allowedPlaceIds": ["p-b"],
            "evidence": [ev],
        }
    )

    # Fact 1: Interpretation / Feature fact (Allowed for Tier B)
    fact_feature = VerifiedFact(
        fact_id="f-feat",
        place_id="p-b",
        text="고즈넉한 마당과 정원이 딸린 한옥",
        kind=ClaimKind.INTERPRETATION,
        evidence_ids=("ev-b-1",),
        support_type="INTERPRETATION",
        time_scope="TIMELESS",
        relation=None,
        tier="B",
    )

    # Fact 2: Conditional preference / experience fact (Allowed for Tier B)
    fact_exp = VerifiedFact(
        fact_id="f-exp",
        place_id="p-b",
        text="조용히 차를 마시기 좋은 분위기",
        kind=ClaimKind.PREFERENCE,
        evidence_ids=("ev-b-1",),
        support_type="CONDITIONAL_PREFERENCE",
        time_scope="TIMELESS",
        relation=None,
        tier="B",
    )

    # Fact 3: Historical Fact (Forbidden for Tier B)
    fact_hist = VerifiedFact(
        fact_id="f-hist",
        place_id="p-b",
        text="조선 세종 때 집현전 학사가 거주하던 터",
        kind=ClaimKind.FACT,
        evidence_ids=("ev-b-1",),
        support_type="HISTORICAL_FACT",
        time_scope="TIMELESS",
        relation=None,
        tier="B",
    )

    plan = ApprovedQueryPlan.model_validate(
        {
            "schemaVersion": "ai-approved-plan.v1",
            "planVersion": "ai-query-plan.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "approvedPlanHash": "sha256:" + "a" * 64,
            "approvedRoute": "HYBRID",
            "approvedRetrievalMode": "HYBRID",
            "approvedFilters": {
                "filterHash": "sha256:" + "a" * 64,
                "publicOnly": True,
                "placeIds": None,
                "regionCodes": None,
                "categoryCodes": None,
                "pinnedPlaceIds": [],
                "excludedPlaceIds": [],
            },
            "approvedCanonicalFields": ["PUBLIC_ADDRESS"],
            "semanticQuery": "고즈넉한 한옥",
            "versions": {
                "corpusRevision": "corpus-1",
                "configHash": "sha256:" + "a" * 64,
                "questionDictionaryVersion": "questions-1",
                "sourceRevocationSequence": 7,
            },
            "queryGrantId": None,
        }
    )

    gen_input = GenerationInput(
        operation="RECOMMEND",
        approved_plan=plan,
        evidence_set=ev_set,
        documents=(
            SourceDocument(
                corpus_revision="corpus-1",
                source_id="s-b",
                source_revision="r-b",
                text="고즈넉한 마당과 정원이 딸린 한옥으로 다도 체험이 가능합니다.",
            ),
        ),
        verified_facts=(fact_feature, fact_exp, fact_hist),
        current_versions=plan.versions,
        revoked_sources=(),
    )

    output = ModelProposal.model_validate(
        {
            "places": [
                {
                    "placeId": "p-b",
                    "reasonClaims": [
                        {
                            "claimId": "c-1",
                            "factId": "f-feat",
                            "text": "고즈넉한 마당과 정원이 딸린 한옥",
                            "kind": "INTERPRETATION",
                            "evidenceIds": ["ev-b-1"],
                        },
                        {
                            "claimId": "c-2",
                            "factId": "f-exp",
                            "text": "조용히 차를 마시기 좋은 분위기",
                            "kind": "PREFERENCE",
                            "evidenceIds": ["ev-b-1"],
                        },
                        {
                            "claimId": "c-3",
                            "factId": "f-hist",
                            "text": "조선 세종 때 집현전 학사가 거주하던 터",
                            "kind": "FACT",
                            "evidenceIds": ["ev-b-1"],
                        },
                    ],
                }
            ],
            "summaryClaims": [],
        }
    )

    places, summary, held = validate_output(output, gen_input)

    # Acceptance criterion: Feature and Experience claims allowed, Historical fact held
    assert len(places) == 1
    assert len(places[0].reason_claims) == 2
    claim_ids = {c.claim_id for c in places[0].reason_claims}
    assert claim_ids == {"c-1", "c-2"}
    assert held == 1


def test_coverage_analyzer() -> None:
    sample_records = [
        {
            "public_id": "p-1",
            "category": "HANOK",
            "detail_overview": "설명 있음",
            "address": "서울",
        },
        {
            "public_id": "p-2",
            "category": "HANOK",
            "version_overview": "버전 설명",
            "address": "경기",
        },
        {"public_id": "p-3", "category": "CAFE", "address": "부산"},  # No description
    ]
    stats = analyze_catalog_items(sample_records)
    assert stats.total_places == 3
    assert stats.places_with_any_description == 2
    assert stats.overall_coverage_rate == round((2 / 3) * 100, 2)
