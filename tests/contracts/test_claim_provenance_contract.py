"""Contract tests for Issue #165: claim support_type, provenance, and unverifiedConditions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from onmaru_ai.contracts.models import Claim, Evidence, ValidatedProposal

_DIGEST = "sha256:" + "a" * 64


def _base_proposal_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "schemaVersion": "ai-validated-proposal.v1",
        "runId": "11111111-1111-4111-8111-111111111111",
        "planHash": _DIGEST,
        "versions": {
            "corpusRevision": "corpus-v1",
            "configHash": _DIGEST,
            "questionDictionaryVersion": "qd-v1",
            "sourceRevocationSequence": 1,
        },
        "candidatePlaceIds": ["place-1"],
        "places": [
            {
                "placeId": "place-1",
                "reasonClaims": [
                    {
                        "claimId": "claim-1",
                        "text": "서울 종로구에 위치한 카페입니다.",
                        "kind": "FACT",
                        "evidenceIds": ["ev-1"],
                        "tier": "A",
                    }
                ],
            }
        ],
        "summaryClaims": [],
        "retrievalStatus": "COMPLETE",
        "generationStatus": "GENERATED",
        "failureStage": None,
    }
    payload.update(overrides)
    return payload


def test_claim_tier_and_support_type_policy() -> None:
    # Tier A allows FACT + CANONICAL_VALUE
    c_a = Claim.model_validate(
        {
            "claimId": "c1",
            "text": "종로구 위치",
            "kind": "FACT",
            "evidenceIds": ["e1"],
            "tier": "A",
            "supportType": "CANONICAL_VALUE",
        }
    )
    assert c_a.support_type == "CANONICAL_VALUE"

    # Tier A forbids HISTORICAL_FACT, VERIFIED_RELATION, PREFERENCE
    for bad_support in (
        "HISTORICAL_FACT",
        "VERIFIED_RELATION",
        "CONDITIONAL_PREFERENCE",
        "INTERPRETATION",
    ):
        with pytest.raises(ValidationError):
            Claim.model_validate(
                {
                    "claimId": "c-bad",
                    "text": "위조 주장",
                    "kind": "FACT",
                    "evidenceIds": ["e1"],
                    "tier": "A",
                    "supportType": bad_support,
                }
            )

    # Tier B allows CONDITIONAL_PREFERENCE / INTERPRETATION, forbids HISTORICAL_FACT / RELATION
    c_b = Claim.model_validate(
        {
            "claimId": "c2",
            "text": "조용한 분위기",
            "kind": "PREFERENCE",
            "evidenceIds": ["e1"],
            "tier": "B",
            "supportType": "CONDITIONAL_PREFERENCE",
        }
    )
    assert c_b.tier == "B"

    for bad_b in ("HISTORICAL_FACT", "VERIFIED_RELATION"):
        with pytest.raises(ValidationError):
            Claim.model_validate(
                {
                    "claimId": "c-bad-b",
                    "text": "역사적 사실 위조",
                    "kind": "FACT",
                    "evidenceIds": ["e1"],
                    "tier": "B",
                    "supportType": bad_b,
                }
            )

    # Tier C allows all support types
    c_c = Claim.model_validate(
        {
            "claimId": "c3",
            "text": "1920년 개관",
            "kind": "FACT",
            "evidenceIds": ["e1"],
            "tier": "C",
            "supportType": "HISTORICAL_FACT",
        }
    )
    assert c_c.support_type == "HISTORICAL_FACT"


def test_evidence_provenance_and_span_forgery_rejected() -> None:
    ev = Evidence.model_validate(
        {
            "evidenceId": "ev-1",
            "chunkId": "chunk-1",
            "placeId": "place-1",
            "sourceId": "src-1",
            "sourceRevision": "rev-1",
            "startOffset": 0,
            "endOffset": 10,
            "tier": "B",
        }
    )
    assert ev.source_id == "src-1"

    with pytest.raises(ValidationError):
        Evidence.model_validate(
            {
                "evidenceId": "ev-bad",
                "chunkId": "chunk-1",
                "placeId": "place-1",
                "sourceId": "src-1",
                "sourceRevision": "rev-1",
                "startOffset": 10,
                "endOffset": 10,
                "tier": "B",
            }
        )


def test_unverified_conditions_reporting_and_legacy_compat() -> None:
    # Legacy payload without unverifiedConditions fields remains valid
    legacy = ValidatedProposal.model_validate(_base_proposal_payload())
    assert legacy.unverified_conditions_status is None
    assert legacy.unverified_conditions is None

    # Explicit NOT_REPORTED without list
    not_reported = ValidatedProposal.model_validate(
        _base_proposal_payload(unverifiedConditionsStatus="NOT_REPORTED")
    )
    assert not_reported.unverified_conditions_status == "NOT_REPORTED"
    assert not_reported.unverified_conditions is None

    # Explicit REPORTED with empty list (distinct from NOT_REPORTED)
    reported_empty = ValidatedProposal.model_validate(
        _base_proposal_payload(unverifiedConditionsStatus="REPORTED", unverifiedConditions=[])
    )
    assert reported_empty.unverified_conditions_status == "REPORTED"
    assert reported_empty.unverified_conditions == ()

    # Explicit REPORTED with conditions
    reported_list = ValidatedProposal.model_validate(
        _base_proposal_payload(
            unverifiedConditionsStatus="REPORTED",
            unverifiedConditions=["주차 가능 여부"],
        )
    )
    assert reported_list.unverified_conditions == ("주차 가능 여부",)

    # Invalid combinations rejected
    with pytest.raises(ValidationError):
        ValidatedProposal.model_validate(
            _base_proposal_payload(
                unverifiedConditionsStatus="NOT_REPORTED",
                unverifiedConditions=[],
            )
        )
    with pytest.raises(ValidationError):
        ValidatedProposal.model_validate(
            _base_proposal_payload(unverifiedConditionsStatus="REPORTED")
        )
    with pytest.raises(ValidationError):
        ValidatedProposal.model_validate(
            _base_proposal_payload(unverifiedConditions=["주차"])
        )
