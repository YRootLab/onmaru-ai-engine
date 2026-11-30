"""Tests for PlanProposal v2 steps, closed tools, and intent templates (Issue #133)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from onmaru_ai.contracts import (
    ApprovedQueryPlan,
    ContractViolation,
    PlanProposal,
    PlanStep,
    SafeQueryRequest,
    validate_plan,
)
from onmaru_ai.orchestration.engine import OrchestrationEngine, OrchestrationError
from onmaru_ai.orchestration.templates import (
    convert_v1_plan_to_v2_steps,
    create_itinerary_template,
    create_similar_places_template,
)
from onmaru_ai.retrieval.tools.registry import (
    ClosedToolRegistry,
    StepExecutionOutput,
    ToolPlaceRecord,
    haversine_distance_km,
)

FIXTURES_DIR = Path(__file__).parents[1] / "contracts" / "fixtures"


SAMPLE_CATALOG: tuple[ToolPlaceRecord, ...] = (
    ToolPlaceRecord(
        place_id="place-gyeongbokgung",
        name="경복궁",
        category_code="PALACE",
        region_code="kr-11",
        address="서울 종로구 사직로 161",
        latitude=37.5796,
        longitude=126.9770,
        concepts=("PALACE", "HISTORIC", "HANOK"),
        aliases=("경복궁", "Gyeongbokgung"),
    ),
    ToolPlaceRecord(
        place_id="place-changdeokgung",
        name="창덕궁",
        category_code="PALACE",
        region_code="kr-11",
        address="서울 종로구 율곡로 99",
        latitude=37.5794,
        longitude=126.9910,
        concepts=("PALACE", "HISTORIC", "UNESCO"),
        aliases=("창덕궁", "후원"),
    ),
    ToolPlaceRecord(
        place_id="place-bukchon",
        name="북촌한옥마을",
        category_code="HANOK",
        region_code="kr-11",
        address="서울 종로구 계동길 37",
        latitude=37.5826,
        longitude=126.9835,
        concepts=("HANOK", "WALKABLE", "TRADITIONAL"),
        aliases=("북촌", "한옥마을"),
    ),
    ToolPlaceRecord(
        place_id="place-tongin-market",
        name="통인시장",
        category_code="MARKET",
        region_code="kr-11",
        address="서울 종로구 자하문로15길 18",
        latitude=37.5808,
        longitude=126.9705,
        concepts=("MARKET", "FOOD", "TRADITIONAL"),
        aliases=("통인시장", "도시락카페"),
    ),
    ToolPlaceRecord(
        place_id="place-gwangjang-market",
        name="광장시장",
        category_code="MARKET",
        region_code="kr-11",
        address="서울 종로구 창경궁로 88",
        latitude=37.5701,
        longitude=126.9997,
        concepts=("MARKET", "FOOD", "STREET_FOOD"),
        aliases=("광장시장", "빈대떡"),
    ),
    ToolPlaceRecord(
        place_id="place-1",
        name="북촌 한옥마을",
        category_code="HANOK",
        region_code="SEOUL",
        address="서울 종로구 계동길 37",
        latitude=37.5826,
        longitude=126.9835,
        concepts=("HANOK", "WALKABLE", "QUIET"),
        aliases=("북촌", "한옥마을"),
    ),
    ToolPlaceRecord(
        place_id="place-haeundae",
        name="해운대해수욕장",
        category_code="BEACH",
        region_code="kr-26",
        address="부산 해운대구 해운대해변로 264",
        latitude=35.1587,
        longitude=129.1603,
        concepts=("BEACH", "OCEAN", "WALKABLE"),
        aliases=("해운대", "해변"),
    ),
)


def _load_approved_plan(name: str = "accepted-approved-hybrid") -> ApprovedQueryPlan:
    with open(FIXTURES_DIR / f"{name}.json", encoding="utf-8") as f:
        data = json.load(f)
    return ApprovedQueryPlan.model_validate(data["payload"])


def _load_plan_proposal() -> PlanProposal:
    with open(FIXTURES_DIR / "accepted-approved-hybrid.json", encoding="utf-8") as f:
        data = json.load(f)
    return PlanProposal.model_validate(data["context"]["proposal"])


def _load_safe_request() -> SafeQueryRequest:
    with open(FIXTURES_DIR / "accepted-approved-hybrid.json", encoding="utf-8") as f:
        data = json.load(f)
    return SafeQueryRequest.model_validate(data["context"]["request"])


# ---------------------------------------------------------------------------
# Acceptance Criterion 1: v1 계획이 v2 경로에서 그대로 동작한다
# ---------------------------------------------------------------------------


def test_v1_plan_converts_to_v2_steps() -> None:
    plan = _load_approved_plan()
    steps = convert_v1_plan_to_v2_steps(plan)
    assert len(steps) == 1
    assert steps[0].step_id == "step-1"
    assert steps[0].tool == "search_places"
    assert steps[0].max_candidates <= 50


@pytest.mark.anyio
async def test_v1_plan_executes_seamlessly_in_v2_engine_path() -> None:
    plan = _load_approved_plan()

    tool_registry = ClosedToolRegistry(catalog=SAMPLE_CATALOG)
    generator = AsyncMock()
    mock_proposal = MagicMock()
    mock_proposal.places = [{"place_id": "place-bukchon"}]
    generator.generate.return_value = mock_proposal

    engine = OrchestrationEngine(
        generator=generator,
        tool_registry=tool_registry,
        enable_plan_v2=True,
    )

    result = await engine.execute_run_v2(plan, snapshot=MagicMock())
    assert result.status == "SUCCESS"
    assert result.proposal is not None
    assert result.candidate_set is not None
    assert len(result.candidate_set.candidates) > 0
    generator.generate.assert_awaited_once()


# ---------------------------------------------------------------------------
# Acceptance Criterion 2: 유사 장소·복합 코스 평가셋이 통과한다
# ---------------------------------------------------------------------------


def test_haversine_distance_calculation() -> None:
    # Gyeongbokgung to Tongin Market ~ 0.6 km
    dist = haversine_distance_km(37.5796, 126.9770, 37.5808, 126.9705)
    assert 0.5 < dist < 1.0


@pytest.mark.anyio
async def test_similar_places_template_retrieves_and_grounds_candidates() -> None:
    """Evaluates SIMILAR_PLACES intent: e.g. '경복궁 같은 곳'."""
    steps = create_similar_places_template("경복궁", region_code="kr-11", limit=3)
    assert len(steps) == 3
    assert steps[0].tool == "resolve_place"
    assert steps[1].tool == "similar_places"
    assert steps[2].tool == "get_place_facts"

    tool_registry = ClosedToolRegistry(catalog=SAMPLE_CATALOG)
    step_results: dict[str, StepExecutionOutput] = {}

    # Step 1: resolve_place
    out1 = await tool_registry.execute_step(steps[0], step_results)
    assert out1.data["resolved"] is True
    assert out1.data["place_id"] == "place-gyeongbokgung"
    step_results[steps[0].step_id] = out1

    # Step 2: similar_places
    out2 = await tool_registry.execute_step(steps[1], step_results)
    assert len(out2.candidates) > 0
    # Reference place must NOT be included in similar places
    assert all(c.place_id != "place-gyeongbokgung" for c in out2.candidates)
    # Changdeokgung (another PALACE in kr-11) should be top similar place
    assert any(c.place_id == "place-changdeokgung" for c in out2.candidates)
    step_results[steps[1].step_id] = out2

    # Step 3: get_place_facts
    out3 = await tool_registry.execute_step(steps[2], step_results)
    assert "place-changdeokgung" in out3.data["facts"]
    fact = out3.data["facts"]["place-changdeokgung"]["tier_a"]
    assert fact["name"] == "창덕궁"
    assert fact["category_code"] == "PALACE"


@pytest.mark.anyio
async def test_itinerary_template_retrieves_and_grounds_course() -> None:
    """Evaluates ITINERARY intent: e.g. '한옥 정취 + 시장 먹거리'."""
    steps = create_itinerary_template(
        primary_query="북촌한옥마을",
        primary_category="HANOK",
        secondary_category="MARKET",
        region_code="kr-11",
        radius_km=3.0,
        primary_limit=2,
        secondary_limit=2,
    )
    assert len(steps) == 3
    assert steps[0].tool == "search_places"
    assert steps[1].tool == "nearby"
    assert steps[2].tool == "get_place_facts"

    tool_registry = ClosedToolRegistry(catalog=SAMPLE_CATALOG)
    step_results: dict[str, StepExecutionOutput] = {}

    # Step 1: search_places
    out1 = await tool_registry.execute_step(steps[0], step_results)
    assert len(out1.candidates) > 0
    assert out1.candidates[0].place_id == "place-bukchon"
    step_results[steps[0].step_id] = out1

    # Step 2: nearby markets
    out2 = await tool_registry.execute_step(steps[1], step_results)
    assert len(out2.candidates) > 0
    # Tongin Market and/or Gwangjang Market should be found nearby Bukchon (< 3km)
    market_ids = {c.place_id for c in out2.candidates}
    assert "place-tongin-market" in market_ids or "place-gwangjang-market" in market_ids
    # Bukchon itself must be excluded from nearby
    assert "place-bukchon" not in market_ids
    step_results[steps[1].step_id] = out2

    # Step 3: get_place_facts for combined places
    out3 = await tool_registry.execute_step(steps[2], step_results)
    combined_pids = set(out3.data["place_ids"])
    assert "place-bukchon" in combined_pids
    assert any(m in combined_pids for m in ("place-tongin-market", "place-gwangjang-market"))


@pytest.mark.anyio
async def test_eval_dialog_scenarios_composite_course_execution() -> None:
    """Verifies that composite multi-turn course scenarios from dialog_scenarios pass."""
    dialog_path = Path(__file__).parents[2] / "evals" / "datasets" / "dialog_scenarios.json"
    data = json.loads(dialog_path.read_text(encoding="utf-8"))
    scenario = next(s for s in data["scenarios"] if s["id"] == "eval-dialog-001")
    first_turn = scenario["turns"][0]

    # Query: "서울 종로 쪽으로 한옥이랑 고즈넉한 골목 걸을 수 있는 코스 추천해줘"
    query = first_turn["query"]
    region = first_turn["requiredSlots"]["where"]

    steps = create_itinerary_template(
        primary_query=query,
        primary_category="HANOK",
        secondary_category="MARKET",
        region_code=region,
        radius_km=5.0,
        primary_limit=2,
        secondary_limit=2,
    )
    tool_registry = ClosedToolRegistry(catalog=SAMPLE_CATALOG)
    step_results: dict[str, StepExecutionOutput] = {}

    for step in steps:
        out = await tool_registry.execute_step(step, step_results)
        step_results[step.step_id] = out

    final_output = step_results["step-3"]
    assert len(final_output.data["place_ids"]) > 0
    # Facts were verified and extracted
    facts = final_output.data["facts"]
    assert len(facts) > 0
    for pid in final_output.data["place_ids"]:
        assert pid in facts
        assert "name" in facts[pid]["tier_a"]


# ---------------------------------------------------------------------------
# Acceptance Criterion 3: 단계 수·후보 상한을 넘는 계획이 거절된다
# ---------------------------------------------------------------------------


def test_reject_plan_exceeding_four_steps() -> None:
    five_steps = tuple(
        PlanStep(
            step_id=f"step-{i}",
            tool="search_places",
            arguments={"query": f"q{i}"},
            max_candidates=10,
        )
        for i in range(1, 6)
    )
    proposal_dict = _load_plan_proposal().model_dump(by_alias=True)
    proposal_dict["steps"] = [s.model_dump(by_alias=True) for s in five_steps]
    with pytest.raises(ValidationError, match="max 4 steps"):
        PlanProposal.model_validate(proposal_dict)


def test_reject_step_exceeding_candidate_bound() -> None:
    with pytest.raises(ValidationError, match="less than or equal to 50"):
        PlanStep(
            step_id="step-1",
            tool="search_places",
            arguments={"query": "test"},
            max_candidates=51,
        )


def test_engine_rejects_plan_exceeding_step_bound() -> None:
    plan = _load_approved_plan()
    too_many_steps = tuple(
        PlanStep(
            step_id=f"step-{i}",
            tool="search_places",
            arguments={"query": f"q{i}"},
            max_candidates=10,
        )
        for i in range(1, 6)
    )
    object.__setattr__(plan, "steps", too_many_steps)

    engine = OrchestrationEngine(enable_plan_v2=True)
    with pytest.raises(OrchestrationError, match="max 4 steps"):
        import anyio

        anyio.run(engine.execute_run_v2, plan, MagicMock())


def test_validate_plan_contract_rejection() -> None:
    request = _load_safe_request()
    proposal = _load_plan_proposal()
    five_steps = tuple(
        PlanStep(
            step_id=f"step-{i}",
            tool="search_places",
            arguments={"query": f"q{i}"},
            max_candidates=10,
        )
        for i in range(1, 6)
    )
    # Bypass pydantic validation directly to test contract authority rejection
    object.__setattr__(proposal, "steps", five_steps)
    with pytest.raises(ContractViolation):
        validate_plan(request, proposal)


# ---------------------------------------------------------------------------
# Feature Flag Gating
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_feature_flag_disabled_by_default() -> None:
    plan = _load_approved_plan()
    object.__setattr__(
        plan,
        "steps",
        (
            PlanStep(
                step_id="step-1",
                tool="search_places",
                arguments={"query": "test"},
                max_candidates=10,
            ),
        ),
    )

    engine = OrchestrationEngine(enable_plan_v2=False)
    with pytest.raises(OrchestrationError, match="disabled by feature flag"):
        await engine.execute_run(plan, snapshot=MagicMock())


@pytest.mark.anyio
async def test_feature_flag_enabled_allows_execution() -> None:
    plan = _load_approved_plan()
    object.__setattr__(
        plan,
        "steps",
        (
            PlanStep(
                step_id="step-1",
                tool="search_places",
                arguments={"query": "경복궁"},
                max_candidates=10,
            ),
        ),
    )

    generator = AsyncMock()
    mock_proposal = MagicMock()
    mock_proposal.places = [{"place_id": "place-gyeongbokgung"}]
    generator.generate.return_value = mock_proposal

    tool_registry = ClosedToolRegistry(catalog=SAMPLE_CATALOG)
    engine = OrchestrationEngine(
        generator=generator,
        tool_registry=tool_registry,
        enable_plan_v2=True,
    )
    result = await engine.execute_run(plan, snapshot=MagicMock())
    assert result.status == "SUCCESS"
