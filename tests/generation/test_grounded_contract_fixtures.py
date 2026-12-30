"""Grounding contract checks shared by the fixed W0 fixtures and the Gemini generation path.

The fixed fixtures in ``tests/contracts/fixtures`` are the contract authority. Gemini output
is only accepted when it reproduces the same claim -> evidence -> place binding. A canonical
Spring lookup is never converted into passage evidence.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from onmaru_ai.composition import ProductionEvidenceGenerator
from onmaru_ai.contracts import (
    ApprovedQueryPlan,
    ContractViolation,
    EvidenceSet,
    ValidatedProposal,
    validate_artifact,
)
from onmaru_ai.generation import EvidenceGenerator, GenerationInput
from onmaru_ai.observability import InMemoryTelemetrySink
from onmaru_ai.providers.gemini.adapter import GeminiAdapter
from onmaru_ai.providers.gemini.models import (
    GeminiConfig,
    GeminiPricing,
    GeminiTransportRequest,
    GeminiTransportResponse,
)

CONTRACT_FIXTURES = Path(__file__).parents[1] / "contracts" / "fixtures"
FACT_TEXT = "차분하게 둘러볼 수 있는 한옥입니다."


def contract_payload(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((CONTRACT_FIXTURES / f"{name}.json").read_text())
    payload: dict[str, Any] = data["payload"]
    return payload


class FixedOutputTransport:
    def __init__(self, output: object) -> None:
        self.output = output
        self.requests: list[GeminiTransportRequest] = []

    async def generate(self, request: GeminiTransportRequest) -> GeminiTransportResponse:
        self.requests.append(request)
        return GeminiTransportResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": json.dumps(self.output)}]}}]},
        )

    async def stream(
        self, request: GeminiTransportRequest
    ) -> AsyncIterator[GeminiTransportResponse]:
        raise AssertionError("grounded generation must not stream")
        yield  # pragma: no cover


def assert_claims_bound_to_same_place(
    proposal: ValidatedProposal, evidence_set: EvidenceSet
) -> None:
    place_by_evidence = {item.evidence_id: item.place_id for item in evidence_set.evidence}
    for place in proposal.places:
        assert place.reason_claims, "every place needs at least one reason claim"
        for claim in place.reason_claims:
            assert claim.evidence_ids, "claims must cite evidence"
            for evidence_id in claim.evidence_ids:
                assert place_by_evidence[evidence_id] == place.place_id


def gemini_generation_input() -> dict[str, Any]:
    """Fixed plan + evidence, with a source document aligned to the fixed fact text.

    The fixed evidence span is re-derived to cover the whole fact so the span check in the
    generator can compare exact text; plan, evidence IDs, place IDs and versions are unchanged.
    """
    plan = contract_payload("accepted-approved-hybrid")
    evidence = contract_payload("accepted-evidenceset")
    evidence["evidence"][0]["endOffset"] = len(FACT_TEXT)
    return {
        "operation": "EXPLAIN",
        "approvedPlan": plan,
        "evidenceSet": evidence,
        "currentVersions": plan["versions"],
        "revokedSources": [],
        "documents": [
            {
                "sourceId": evidence["evidence"][0]["sourceId"],
                "sourceRevision": evidence["evidence"][0]["sourceRevision"],
                "corpusRevision": plan["versions"]["corpusRevision"],
                "text": FACT_TEXT,
            }
        ],
        "verifiedFacts": [
            {
                "factId": "fact-1",
                "placeId": "place-1",
                "text": FACT_TEXT,
                "kind": "FACT",
                "evidenceIds": ["evidence-1"],
                "supportType": "CANONICAL_VALUE",
                "timeScope": "TIMELESS",
                "relation": None,
            }
        ],
    }


def test_fixed_contract_fixtures_validate_as_a_grounded_set() -> None:
    plan = ApprovedQueryPlan.model_validate(contract_payload("accepted-approved-hybrid"))
    evidence = EvidenceSet.model_validate(contract_payload("accepted-evidenceset"))
    proposal = ValidatedProposal.model_validate(contract_payload("accepted-validatedproposal"))

    validate_artifact(evidence, plan, current_versions=plan.versions)
    validate_artifact(proposal, plan, current_versions=plan.versions, evidence_set=evidence)
    assert_claims_bound_to_same_place(proposal, evidence)


def test_gemini_output_reproducing_fixed_fixture_passes_contract_validation() -> None:
    data = gemini_generation_input()
    gemini_output = {
        "places": [
            {
                "placeId": "place-1",
                "reasonClaims": [
                    {
                        "claimId": "claim-1",
                        "factId": "fact-1",
                        "text": FACT_TEXT,
                        "kind": "FACT",
                        "evidenceIds": ["evidence-1"],
                    }
                ],
            }
        ],
        "summaryClaims": [],
    }
    transport = FixedOutputTransport(gemini_output)
    adapter = GeminiAdapter(
        GeminiConfig("grounded-test", "gemini-test", 2048, GeminiPricing(0, 0)),
        transport,
        api_key="synthetic-key",
        telemetry_sink=InMemoryTelemetrySink(),
    )
    result = asyncio.run(
        EvidenceGenerator(adapter).generate(
            GenerationInput.model_validate(data),
            timeout_seconds=1,
        )
    )

    assert result.fallback is None
    assert len(transport.requests) == 1
    proposal = result.proposal
    assert proposal.generation_status == "GENERATED"
    assert proposal.candidate_place_ids == ("place-1",)
    evidence = EvidenceSet.model_validate(data["evidenceSet"])
    validate_artifact(
        proposal,
        ApprovedQueryPlan.model_validate(data["approvedPlan"]),
        current_versions=evidence.versions,
        evidence_set=evidence,
    )
    assert_claims_bound_to_same_place(proposal, evidence)


def test_gemini_claim_citing_other_place_evidence_is_rejected_before_publish() -> None:
    data = gemini_generation_input()
    evidence = data["evidenceSet"]
    evidence["evidence"].append(
        {
            **evidence["evidence"][0],
            "evidenceId": "evidence-2",
            "chunkId": "chunk-2",
            "placeId": "place-2",
        }
    )
    evidence["allowedPlaceIds"] = ["place-1", "place-2"]
    output = {
        "places": [
            {
                "placeId": "place-1",
                "reasonClaims": [
                    {
                        "claimId": "claim-1",
                        "factId": "fact-1",
                        "text": FACT_TEXT,
                        "kind": "FACT",
                        "evidenceIds": ["evidence-2"],
                    }
                ],
            }
        ],
        "summaryClaims": [],
    }
    adapter = GeminiAdapter(
        GeminiConfig("grounded-test", "gemini-test", 2048, GeminiPricing(0, 0)),
        FixedOutputTransport(output),
        api_key="synthetic-key",
        telemetry_sink=InMemoryTelemetrySink(),
    )
    result = asyncio.run(
        EvidenceGenerator(adapter).generate(GenerationInput.model_validate(data), timeout_seconds=1)
    )

    assert result.fallback is not None
    assert result.proposal.places == ()
    assert result.proposal.generation_status != "GENERATED"


def test_lookup_projection_is_never_fabricated_into_corpus_evidence() -> None:
    plan = ApprovedQueryPlan.model_validate(contract_payload("accepted-approved-hybrid"))
    class Provider:
        async def generate(self, *_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("generation needs corpus evidence and reviewed facts")

    result = asyncio.run(
        ProductionEvidenceGenerator(
            EvidenceGenerator(Provider())  # type: ignore[arg-type]
        ).generate(
            plan, evidence_set=None, lookup_outcome=object(), snapshot=None
        )
    )
    assert result is None


def test_claim_pointing_at_evidence_of_another_place_is_a_contract_violation() -> None:
    plan = ApprovedQueryPlan.model_validate(contract_payload("accepted-approved-hybrid"))
    evidence = EvidenceSet.model_validate(contract_payload("accepted-evidenceset"))
    proposal_payload = contract_payload("accepted-validatedproposal")
    proposal_payload["places"][0]["placeId"] = "place-other"
    proposal_payload["candidatePlaceIds"] = ["place-other"]
    proposal = ValidatedProposal.model_validate(proposal_payload)

    with pytest.raises(ContractViolation):
        validate_artifact(proposal, plan, current_versions=plan.versions, evidence_set=evidence)


def test_hanok_evidence_and_shortfall_preserve_contract() -> None:
    from unittest.mock import MagicMock

    from onmaru_ai.composition import _hanok_evidence, _report_hanok_shortfall

    plan = ApprovedQueryPlan.model_validate(contract_payload("accepted-approved-hybrid"))
    plan = plan.model_copy(update={"semantic_query": "서울 한옥 4곳"})
    evidence = EvidenceSet.model_validate(contract_payload("accepted-evidenceset"))
    proposal = ValidatedProposal.model_validate(contract_payload("accepted-validatedproposal"))
    snapshot = MagicMock()
    snapshot.versions = plan.versions
    row = {
        "source_id": evidence.evidence[0].source_id,
        "source_revision": evidence.evidence[0].source_revision,
        "title": "일반 식당", "category_code": "HANOK_EXPERIENCE",
        "normalized_text": "한옥마을 근처의 전통 음식점",
    }
    snapshot.connection.execute.return_value.fetchall.return_value = [row]
    assert not _hanok_evidence(plan, evidence, snapshot).allowed_place_ids
    row["normalized_text"] = "한옥을 개조한 식당"
    assert _hanok_evidence(plan, evidence, snapshot).allowed_place_ids
    updated = _report_hanok_shortfall(plan, proposal)
    assert updated.unverified_conditions and "4곳" in updated.unverified_conditions[-1]
    assert updated.places == proposal.places
