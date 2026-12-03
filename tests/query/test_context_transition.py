"""The planner exports only the existing resolver's safe transition decision."""
from __future__ import annotations

import json
from dataclasses import replace

import pytest
from pydantic import TypeAdapter, ValidationError

from onmaru_ai.contracts import (
    ContractViolation,
    PlanProposal,
    compute_plan_hash,
    validate_approval,
    validate_plan,
)
from tests.query.test_references import _make_catalog, _make_context, _make_request


@pytest.mark.parametrize("query,expected", [
    ("부산 여행지 추천해줘", "RESET"),
    ("거기 이야기 들려줘", "CONTINUE"),
    ("그거 말고 다른 데 추천해줘", "CONTINUE"),
    ("서울 말고 부산으로 바꿔줘", "CONTINUE"),
])
def test_successful_context_plan_exports_transition(query: str, expected: str) -> None:
    from onmaru_ai.query.planner import QueryPlanner

    req = _make_request(query, _make_context())
    plan = QueryPlanner(catalog=_make_catalog()).plan(req)
    assert plan.route != "CLARIFY_OR_SCOPE"
    assert plan.failure_code is None
    assert plan.model_dump(mode="json", by_alias=True)["contextTransition"] == expected
    validate_plan(req, plan)


@pytest.mark.parametrize("query,with_context", [
    ("경복궁 설명해줘", False),
    ("세 번째 곳 설명해줘", True),
    ("오늘 날씨 어때", True),
])
def test_non_answer_or_legacy_plan_omits_transition(query: str, with_context: bool) -> None:
    from onmaru_ai.query.planner import QueryPlanner

    req = _make_request(query, _make_context() if with_context else None)
    plan = QueryPlanner(catalog=_make_catalog()).plan(req)
    assert "contextTransition" not in plan.model_dump(mode="json", by_alias=True)
    assert "contextTransition" not in json.loads(plan.model_dump_json(by_alias=True))
    assert "contextTransition" not in TypeAdapter(PlanProposal).dump_python(
        plan, mode="json", by_alias=True
    )


def test_transition_changes_and_removal_invalidate_approval() -> None:
    from onmaru_ai.contracts import ApprovedQueryPlan
    from onmaru_ai.query.planner import QueryPlanner

    req = _make_request("부산 여행지 추천해줘", _make_context())
    plan = QueryPlanner(catalog=_make_catalog()).plan(req)
    approved = ApprovedQueryPlan.model_validate({
        "schemaVersion": "ai-approved-plan.v1", "planVersion": plan.plan_version,
        "runId": plan.run_id, "approvedPlanHash": plan.plan_hash,
        "approvedRoute": plan.route, "approvedRetrievalMode": plan.retrieval_mode,
        "approvedCanonicalFields": plan.requested_canonical_fields,
        "approvedFilters": plan.proposed_filters, "semanticQuery": plan.semantic_query,
        "versions": plan.versions, "queryGrantId": None,
    })
    validate_approval(req, plan, approved)
    for value in ("CONTINUE", None):
        payload = plan.model_dump(mode="json", by_alias=True)
        payload["contextTransition"] = value
        tampered = PlanProposal.model_validate(payload)
        assert compute_plan_hash(tampered) != plan.plan_hash
        with pytest.raises(ContractViolation, match="PLAN_HASH_MISMATCH"):
            validate_approval(req, tampered, approved)
        rehashed = tampered.model_copy(update={"plan_hash": compute_plan_hash(tampered)})
        with pytest.raises(ContractViolation, match="PLAN_HASH_MISMATCH"):
            validate_approval(req, rehashed, approved)


def test_unknown_transition_is_rejected() -> None:
    from onmaru_ai.query.planner import QueryPlanner

    plan = QueryPlanner(catalog=_make_catalog()).plan(_make_request("경복궁 설명해줘"))
    payload = plan.model_dump(mode="json", by_alias=True)
    payload["contextTransition"] = "GUESS"
    with pytest.raises(ValidationError):
        PlanProposal.model_validate(payload)


def test_legacy_omission_and_null_keep_the_same_hash() -> None:
    from onmaru_ai.query.planner import QueryPlanner

    plan = QueryPlanner(catalog=_make_catalog()).plan(_make_request("경복궁 설명해줘"))
    payload = plan.model_dump(mode="json", by_alias=True)
    assert "contextTransition" not in payload
    payload["contextTransition"] = None
    restored = PlanProposal.model_validate(payload)
    assert compute_plan_hash(restored) == plan.plan_hash
    assert "contextTransition" not in restored.model_dump(mode="json", by_alias=True)
    payload["contextTransition"] = "CONTINUE"
    assert compute_plan_hash(PlanProposal.model_validate(payload)) != plan.plan_hash


@pytest.mark.parametrize("shift,expected", [(False, "CONTINUE"), (True, "RESET")])
def test_resolver_decision_is_the_only_source(
    shift: bool, expected: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from onmaru_ai.query.planner import QueryPlanner
    from onmaru_ai.query.references import ReferenceResolver

    resolver = ReferenceResolver(catalog=_make_catalog())
    match = resolver.resolve("경복궁 설명해줘", _make_context())
    monkeypatch.setattr(resolver, "resolve", lambda *_: replace(match, is_topic_shift=shift))
    plan = QueryPlanner(catalog=_make_catalog(), reference_resolver=resolver).plan(
        _make_request("경복궁 설명해줘", _make_context())
    )
    assert plan.model_dump(mode="json", by_alias=True)["contextTransition"] == expected


@pytest.mark.parametrize("failure", ["CLARIFY", "FAILURE", "ASK"])
def test_transition_is_invalid_on_non_answer_plans(failure: str) -> None:
    from onmaru_ai.query.planner import QueryPlanner

    query = "세 번째 곳 설명해줘" if failure == "CLARIFY" else "경복궁 설명해줘"
    plan = QueryPlanner(catalog=_make_catalog()).plan(_make_request(query, _make_context()))
    payload = plan.model_dump(mode="json", by_alias=True)
    payload["contextTransition"] = "RESET"
    if failure == "FAILURE":
        payload["failureCode"] = "PROVIDER_ERROR"
    if failure == "ASK":
        payload["stepSummary"]["decision"] = "ASK"
    with pytest.raises(ValidationError, match="successful answer plan"):
        PlanProposal.model_validate(payload)


def test_failed_build_returns_no_transition_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    import onmaru_ai.query.planner as module

    def reject(*_: object) -> None:
        raise ContractViolation("INVALID_PLAN")

    monkeypatch.setattr(module, "validate_plan", reject)
    with pytest.raises(ContractViolation, match="INVALID_PLAN"):
        module.QueryPlanner(catalog=_make_catalog()).plan(
            _make_request("부산 여행지 추천해줘", _make_context())
        )
