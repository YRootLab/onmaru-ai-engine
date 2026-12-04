"""Tests for Issue #120: step summary and failure reason codes in plan and execute."""

from onmaru_ai.api.plan_execute import ExecutionResult
from onmaru_ai.contracts import (
    FailureReasonCode,
    SafeQueryRequest,
    StepSummary,
    StepSummaryVersions,
)
from onmaru_ai.query.planner import QueryPlanner


def test_failure_reason_code_enum_values() -> None:
    expected_codes = {
        "SAFETY_BLOCKED",
        "OUT_OF_SCOPE",
        "CLARIFY_NEEDED",
        "QU_REJECTED",
        "QU_FALLBACK",
        "NO_CANDIDATES",
        "EVIDENCE_DROPPED",
        "GENERATION_SKIPPED",
        "AI_TIMEOUT",
        "PROVIDER_ERROR",
    }
    actual_codes = {code.value for code in FailureReasonCode}
    assert actual_codes == expected_codes


def test_step_summary_serialization_roundtrip() -> None:
    summary = StepSummary(
        interpretation_status="SUCCESS",
        filled_slots=("SEOUL", "HANOK"),
        llm_used=False,
        llm_fallback=False,
        decision="ANSWER",
        decision_reason="CANONICAL_FACT_ONLY",
        candidate_counts={"sql": 5},
        evidence_passed_count=3,
        evidence_dropped_counts={"unsupported": 2},
        generated=True,
        generation_skip_reason=None,
        latencies_ms={"sql": 12.34},
        versions=StepSummaryVersions(
            image_tag="ai-engine:latest",
            prompt_version="v1",
            corpus_revision="corpus-1",
        ),
    )
    dumped = summary.model_dump(by_alias=True, mode="json")
    assert dumped["interpretationStatus"] == "SUCCESS"
    assert dumped["filledSlots"] == ["SEOUL", "HANOK"]
    assert dumped["llmUsed"] is False
    assert dumped["decision"] == "ANSWER"
    assert dumped["candidateCounts"] == {"sql": 5}
    assert dumped["evidencePassedCount"] == 3
    assert dumped["evidenceDroppedCounts"] == {"unsupported": 2}
    assert dumped["generated"] is True
    assert dumped["generationSkipReason"] is None
    assert dumped["latenciesMs"] == {"sql": 12.34}
    assert dumped["versions"]["corpusRevision"] == "corpus-1"

    restored = StepSummary.model_validate(dumped)
    assert restored.decision == "ANSWER"
    assert restored.filled_slots == ("SEOUL", "HANOK")


def test_query_planner_generates_step_summary_and_failure_code() -> None:
    from onmaru_ai.query.dictionary import CatalogEntry

    req = SafeQueryRequest.model_validate({
        "schemaVersion": "ai-safe-query.v1",
        "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
        "safeQuery": "경복궁 주소",
        "confirmedContext": {
            "regionCode": "SEOUL",
            "pinnedPlaceIds": [],
            "excludedPlaceIds": [],
            "lastConfirmedPlaceIds": [],
        },
        "authorityBounds": {
            "allowedCanonicalFields": ["PUBLIC_ADDRESS"],
            "filters": {
                "filterHash": "sha256:" + "a" * 64,
                "publicOnly": True,
                "placeIds": None,
                "regionCodes": ["SEOUL"],
                "categoryCodes": None,
                "pinnedPlaceIds": [],
                "excludedPlaceIds": [],
            }
        },
        "versions": {
            "corpusRevision": "corpus-1",
            "configHash": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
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
    })
    planner = QueryPlanner(
        catalog=(
            CatalogEntry(code="SEOUL", kind="REGION", display_label="서울"),
            CatalogEntry(code="p1", kind="PLACE", display_label="경복궁", region_code="SEOUL"),
        )
    )
    plan = planner.plan(req)
    assert plan.step_summary is not None
    assert plan.step_summary.decision == "ANSWER"
    assert plan.failure_code is None
    dumped = plan.model_dump(by_alias=True, mode="json")
    assert "stepSummary" in dumped
    assert dumped["stepSummary"]["decision"] == "ANSWER"


def test_query_planner_clarification_out_of_scope_failure_code() -> None:
    req = SafeQueryRequest.model_validate({
        "schemaVersion": "ai-safe-query.v1",
        "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
        "safeQuery": "오늘 날씨 어때",
        "confirmedContext": {
            "regionCode": None,
            "pinnedPlaceIds": [],
            "excludedPlaceIds": [],
            "lastConfirmedPlaceIds": [],
        },
        "authorityBounds": {
            "allowedCanonicalFields": [],
            "filters": {
                "filterHash": "sha256:" + "a" * 64,
                "publicOnly": True,
                "placeIds": None,
                "regionCodes": None,
                "categoryCodes": None,
                "pinnedPlaceIds": [],
                "excludedPlaceIds": [],
            }
        },
        "versions": {
            "corpusRevision": "corpus-1",
            "configHash": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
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
    })
    planner = QueryPlanner()
    plan = planner.plan(req)
    assert plan.route == "CLARIFY_OR_SCOPE"
    assert plan.failure_code == FailureReasonCode.OUT_OF_SCOPE
    assert plan.step_summary is not None
    assert plan.step_summary.decision == "ASK"
    dumped = plan.model_dump(by_alias=True, mode="json")
    assert dumped["failureCode"] == "OUT_OF_SCOPE"


def test_execution_result_serialization_with_step_summary_and_failure_code() -> None:
    summary = StepSummary(
        candidate_counts={"hybrid": 0},
        evidence_passed_count=0,
        decision="ASK",
        decision_reason="NO_CANDIDATES",
    )
    result = ExecutionResult.model_validate({
        "schemaVersion": "ai-execute-result.v1",
        "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
        "planHash": "sha256:5b378f462da239732826ee9d9f9e0a535fe95aa1d1ffb02cdc0a5a4fa935baba",
        "versions": {
            "corpusRevision": "corpus-1",
            "configHash": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "questionDictionaryVersion": "questions-1",
            "sourceRevocationSequence": 7,
        },
        "proposal": None,
        "evidence": None,
        "resultReason": "NO_CANDIDATES",
        "stepSummary": summary,
        "failureCode": "NO_CANDIDATES",
    })
    dumped = result.model_dump(by_alias=True, mode="json")
    assert dumped["resultReason"] == "NO_CANDIDATES"
    assert dumped["failureCode"] == "NO_CANDIDATES"
    assert dumped["stepSummary"]["decision"] == "ASK"


def test_backward_compatibility_omits_none_fields() -> None:
    result = ExecutionResult.model_validate({
        "schemaVersion": "ai-execute-result.v1",
        "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
        "planHash": "sha256:5b378f462da239732826ee9d9f9e0a535fe95aa1d1ffb02cdc0a5a4fa935baba",
        "versions": {
            "corpusRevision": "corpus-1",
            "configHash": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "questionDictionaryVersion": "questions-1",
            "sourceRevocationSequence": 7,
        },
        "proposal": None,
        "evidence": None,
    })
    dumped = result.model_dump(by_alias=True, mode="json")
    assert "stepSummary" not in dumped
    assert "failureCode" not in dumped
