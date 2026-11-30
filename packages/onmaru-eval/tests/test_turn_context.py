from unittest.mock import Mock

import pytest
from onmaru_eval.models import CaseExpected, EvaluationCase
from onmaru_eval.runners.e2e import E2ERunner

from onmaru_ai.contracts.models import ConversationContext, LastResultPlace
from onmaru_ai.generation import GenerationInput
from onmaru_ai.query.dictionary import CatalogEntry


@pytest.fixture(autouse=True)
def forbid_http(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Context planning and replay must never dispatch HTTP")

    monkeypatch.setattr(httpx.Client, "send", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)


def test_plan_observation_delivers_typed_context_without_answering() -> None:
    catalog = (CatalogEntry(code="p-bukchon", kind="PLACE", display_label="북촌 한옥마을"),)
    context = ConversationContext(last_results=(LastResultPlace(place_id="p-bukchon"),))
    case = EvaluationCase(id="reference", query="첫 번째 곳 설명", expected=CaseExpected())
    observation = E2ERunner(catalog=catalog).observe_plan(case, conversation_context=context)
    assert observation.request.conversation_context == context
    assert observation.plan.question_frame.target_place_ids == ("p-bukchon",)
    assert observation.plan.question_frame.operation == "EXPLAIN"
    assert observation.stage == "PLAN_ONLY"
    assert observation.grounded is False


@pytest.mark.parametrize("query,targets,operation", [
    ("거기 설명", ("p-bukchon",), "EXPLAIN"),
    ("2번째 곳 설명", ("p-jeonju",), "EXPLAIN"),
    ("첫 번째랑 두 번째 비교", ("p-bukchon", "p-jeonju"), "COMPARE"),
])
def test_real_reference_planning_never_invokes_generation(
    query: str, targets: tuple[str, ...], operation: str,
) -> None:
    catalog = (
        CatalogEntry(code="p-bukchon", kind="PLACE", display_label="북촌 한옥마을"),
        CatalogEntry(code="p-jeonju", kind="PLACE", display_label="전주 한옥마을"),
    )
    context = ConversationContext(last_results=tuple(
        LastResultPlace(place_id=item.code) for item in catalog
    ))

    def forbidden(*args: object) -> GenerationInput:
        pytest.fail("Plan observation must not execute generation")

    runner = E2ERunner(catalog=catalog, generation_input_loader=forbidden)
    observed = runner.observe_plan(EvaluationCase(
        id="ref", query=query, expected=CaseExpected(),
    ), conversation_context=context)
    assert observed.plan.question_frame.target_place_ids == targets
    assert observed.plan.question_frame.operation == operation
    assert observed.grounded is False


def test_expected_results_do_not_influence_request_or_plan() -> None:
    runner = E2ERunner()
    case = EvaluationCase(id="original", query="한적한 장소 추천", expected=CaseExpected())
    changed = case.model_copy(update={"expected": CaseExpected(
        targets=("fixture-only",), expectedPlaces=({"placeId": "fixture-answer"},),
    ), "is_answerable": False})
    assert runner.observe_plan(case) == runner.observe_plan(changed)


def test_ambiguous_context_is_not_mutated_or_answered() -> None:
    context = ConversationContext(last_results=(LastResultPlace(place_id="p-bukchon"),), loop=2)
    before = context.model_dump()
    observed = E2ERunner().observe_plan(EvaluationCase(
        id="ambiguous", query="세 번째 곳 설명", expected=CaseExpected(),
    ), conversation_context=context)
    assert observed.plan.route == "CLARIFY_OR_SCOPE"
    assert observed.plan.question_frame.target_place_ids == ()
    assert observed.plan.clarification is not None
    assert observed.grounded is False
    assert context.model_dump() == before


def test_current_planner_korean_second_reference_remains_clarification() -> None:
    # Resolver resolves this form, but the current production interpreter rejects it.
    # Observe that boundary without changing query policy or minting confirmed targets.
    context = ConversationContext(last_results=(
        LastResultPlace(place_id="p-bukchon"), LastResultPlace(place_id="p-jeonju"),
    ))
    result = E2ERunner().observe_plan(EvaluationCase(
        id="unsupported", query="두 번째 곳 설명", expected=CaseExpected(),
    ), conversation_context=context)
    assert result.plan.route == "CLARIFY_OR_SCOPE"
    assert result.plan.question_frame.target_place_ids == ()
    assert not result.grounded


@pytest.mark.parametrize("boundary", ["allowlist", "excluded"])
def test_context_cannot_expand_authority_or_invoke_generation(boundary: str) -> None:
    catalog = (CatalogEntry(code="p-bukchon", kind="PLACE", display_label="북촌 한옥마을"),)
    context = ConversationContext(last_results=(LastResultPlace(place_id="p-bukchon"),))
    before = context.model_dump()
    loader = Mock()
    result = E2ERunner(catalog=catalog, generation_input_loader=loader).run_turn(EvaluationCase(
        id=boundary, query="첫 번째 곳 설명", expected=CaseExpected(targets=("p-injected",)),
        authorityBounds={"filters": {
            "filterHash": "sha256:" + "a" * 64, "publicOnly": True,
            "placeIds": ["p-other"] if boundary == "allowlist" else None,
            "regionCodes": None, "categoryCodes": None, "pinnedPlaceIds": [],
            "excludedPlaceIds": ["p-bukchon"] if boundary == "excluded" else [],
        }},
    ), conversation_context=context)
    assert not result.passed
    assert result.outcome != "ANSWERED"
    assert result.observed["grounded"] is False
    assert context.model_dump() == before
    loader.assert_not_called()


def test_plan_only_never_calls_generation_loader() -> None:
    loader = Mock(side_effect=AssertionError("generation must not run"))
    observation = E2ERunner(generation_input_loader=loader).observe_plan(EvaluationCase(
        id="plan-only", query="한적한 장소 추천", expected=CaseExpected(),
    ))
    assert observation.plan.route == "DENSE_ONLY"
    assert observation.stage == "PLAN_ONLY" and observation.grounded is False
    loader.assert_not_called()
