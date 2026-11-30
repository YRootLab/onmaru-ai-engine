"""Unit tests for Grounding Tier A and claim allowance policy (Issue #128)."""

from __future__ import annotations

from unittest.mock import MagicMock

from onmaru_ai.contracts.models import (
    ApprovedQueryPlan,
    CandidateSet,
    Evidence,
    EvidenceSet,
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


def test_tier_a_evidence_generation_for_places_without_reviewed_facts() -> None:
    selector = EvidenceSelector()

    # Mock corpus snapshot where ai.reviewed_facts returns empty rows
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.fetchall.return_value = []
    mock_conn.execute.return_value = mock_cursor

    mock_versions = MagicMock()
    mock_versions.corpus_revision = "corpus-1"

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
                    "chunkId": "chunk-100",
                    "placeId": "p-tourapi-100",
                    "sourceId": "p-tourapi-100",
                    "sourceRevision": "rev-1",
                    "rank": 1,
                    "score": 0.8,
                    "exclusionReason": None,
                }
            ],
        }
    )

    ranked_cands = [
        {
            "place_id": "p-tourapi-100",
            "chunk_id": "chunk-100",
            "source_id": "p-tourapi-100",
            "source_revision": "rev-1",
            "corpus_place_uuid": "p-tourapi-100",
        }
    ]

    ev_set = selector.select_evidence(cand_set, ranked_cands, snapshot=snapshot)

    # Acceptance criterion: place without approved facts is still included via Tier A
    assert "p-tourapi-100" in ev_set.allowed_place_ids
    assert len(ev_set.evidence) == 1
    assert ev_set.evidence[0].tier == "A"
    assert ev_set.evidence[0].place_id == "p-tourapi-100"


def test_tier_a_claim_allowance_forbids_vibe_and_history() -> None:
    # Set up a place with Tier A evidence only
    ev = Evidence.model_validate(
        {
            "evidenceId": "ev-1",
            "chunkId": "chunk-1",
            "placeId": "p1",
            "sourceId": "s1",
            "sourceRevision": "r1",
            "startOffset": 0,
            "endOffset": 10,
            "tier": "A",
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
            "allowedPlaceIds": ["p1"],
            "evidence": [ev],
        }
    )

    # Fact 1: Canonical location fact (Allowed for Tier A)
    fact_location = VerifiedFact(
        fact_id="f-loc",
        place_id="p1",
        text="서울 종로구 사직로 161",
        kind=ClaimKind.FACT,
        evidence_ids=("ev-1",),
        support_type="CANONICAL_VALUE",
        time_scope="TIMELESS",
        relation=None,
        tier="A",
    )

    # Fact 2: Vibe claim (Forbidden for Tier A)
    fact_vibe = VerifiedFact(
        fact_id="f-vibe",
        place_id="p1",
        text="한적하고 고즈넉한 분위기",
        kind=ClaimKind.INTERPRETATION,
        evidence_ids=("ev-1",),
        support_type="INTERPRETATION",
        time_scope="TIMELESS",
        relation=None,
        tier="A",
    )

    # Fact 3: Historical claim (Forbidden for Tier A)
    fact_history = VerifiedFact(
        fact_id="f-hist",
        place_id="p1",
        text="조선 태조 4년에 창건된 정궁",
        kind=ClaimKind.FACT,
        evidence_ids=("ev-1",),
        support_type="HISTORICAL_FACT",
        time_scope="TIMELESS",
        relation=None,
        tier="A",
    )

    # Create GenerationInput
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
            "semanticQuery": "서울 경복궁",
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
                source_id="s1",
                source_revision="r1",
                text="서울 종로구 사직로 161에 위치합니다.",
            ),
        ),
        verified_facts=(fact_location, fact_vibe, fact_history),
        current_versions=plan.versions,
        revoked_sources=(),
    )

    # Output tries to assert all three
    output = ModelProposal.model_validate(
        {
            "places": [
                {
                    "placeId": "p1",
                    "reasonClaims": [
                        {
                            "claimId": "c-1",
                            "factId": "f-loc",
                            "text": "서울 종로구 사직로 161",
                            "kind": "FACT",
                            "evidenceIds": ["ev-1"],
                        },
                        {
                            "claimId": "c-2",
                            "factId": "f-vibe",
                            "text": "한적하고 고즈넉한 분위기",
                            "kind": "INTERPRETATION",
                            "evidenceIds": ["ev-1"],
                        },
                        {
                            "claimId": "c-3",
                            "factId": "f-hist",
                            "text": "조선 태조 4년에 창건된 정궁",
                            "kind": "FACT",
                            "evidenceIds": ["ev-1"],
                        },
                    ],
                }
            ],
            "summaryClaims": [],
        }
    )

    places, summary, held = validate_output(output, gen_input)

    # Acceptance criterion: Vibe and history claims are filtered out for Tier A places
    assert len(places) == 1
    assert len(places[0].reason_claims) == 1
    assert places[0].reason_claims[0].claim_id == "c-1"
    assert places[0].reason_claims[0].tier == "A"
    assert held == 2  # The 2 vibe/history claims were held back
