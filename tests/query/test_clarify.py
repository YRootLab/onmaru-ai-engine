"""Unit tests for clarification loop and sufficiency evaluation (Issue #127)."""
from __future__ import annotations

from onmaru_ai.contracts.models import (
    ClarificationOption,
    SafeQueryRequest,
)
from onmaru_ai.query.clarify import (
    ClarificationManager,
)
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.llm_parser import ParsedTravelSlots
from onmaru_ai.query.planner import QueryPlanner
from onmaru_ai.retrieval.probe import (
    CandidateProbe,
    ProbeResult,
    compute_normalized_entropy,
)


def _make_mock_catalog() -> tuple[CatalogEntry, ...]:
    return (
        CatalogEntry(
            code="p-seoul-1",
            display_label="경복궁",
            region_code="SEOUL",
            category_code="HISTORIC_SITE",
            kind="PLACE",
            status="ACTIVE",
        ),
        CatalogEntry(
            code="p-seoul-2",
            display_label="창덕궁",
            region_code="SEOUL",
            category_code="HISTORIC_SITE",
            kind="PLACE",
            status="ACTIVE",
        ),
        CatalogEntry(
            code="p-jeju-1",
            display_label="성산일출봉",
            region_code="JEJU",
            category_code="GARDEN_ECOLOGY",
            kind="PLACE",
            status="ACTIVE",
        ),
        CatalogEntry(
            code="p-gangwon-1",
            display_label="오죽헌",
            region_code="GANGWON",
            category_code="HISTORIC_SITE",
            kind="PLACE",
            status="ACTIVE",
        ),
        CatalogEntry(
            code="p-jeonju-1",
            display_label="전주한옥마을",
            region_code="JEONBUK",
            category_code="LOCAL_SCENE",
            kind="PLACE",
            status="ACTIVE",
        ),
        CatalogEntry(
            code="p-seoul-cafe-1",
            display_label="삼청동 전통찻집",
            region_code="SEOUL",
            category_code="HANOK_CAFE",
            kind="PLACE",
            status="ACTIVE",
        ),
    )


def _make_request(query: str) -> SafeQueryRequest:
    return SafeQueryRequest.model_validate({
        "schemaVersion": "ai-safe-query.v1",
        "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
        "safeQuery": query,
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
            "allowedCanonicalFields": [
                "PUBLIC_ADDRESS",
                "REGION_CODE",
                "CATEGORY_CODE",
                "PUBLIC_STATUS",
            ],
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
    })


def test_normalized_entropy_calculation() -> None:
    # Empty
    assert compute_normalized_entropy({}) == 0.0
    # Single class: 100% in one bucket -> 0.0
    assert compute_normalized_entropy({"SEOUL": 10}) == 0.0
    # Completely uniform across 2 buckets -> 1.0
    assert compute_normalized_entropy({"SEOUL": 5, "JEJU": 5}) == 1.0
    # Completely uniform across 4 buckets -> 1.0
    assert compute_normalized_entropy({"A": 10, "B": 10, "C": 10, "D": 10}) == 1.0
    # Skewed distribution: between 0.0 and 1.0
    entropy = compute_normalized_entropy({"SEOUL": 90, "JEJU": 10})
    assert 0.0 < entropy < 0.6


def test_candidate_probe_analyzes_catalog_distributions() -> None:
    catalog = _make_mock_catalog()
    probe = CandidateProbe(catalog=catalog)
    result = probe.probe()

    assert result.total_candidates == 6
    assert "SEOUL" in result.region_counts
    assert result.region_counts["SEOUL"] == 3
    assert result.region_entropy > 0.5
    assert len(result.top_regions) >= 3
    assert len(result.top_categories) >= 3


def test_vague_query_asks_search_distance_slot_first() -> None:
    """Acceptance criterion: 막연한 질문은 검색 거리 슬롯(where)을 먼저 묻는다."""
    mgr = ClarificationManager()
    probe_result = ProbeResult(
        total_candidates=25,
        region_counts={"SEOUL": 10, "JEJU": 8, "GANGWON": 7},
        category_counts={"HISTORIC_SITE": 15, "HANOK_CAFE": 10},
        region_entropy=0.98,
        category_entropy=0.97,
        top_regions=("SEOUL", "JEJU", "GANGWON"),
        top_categories=("HISTORIC_SITE", "HANOK_CAFE"),
        candidate_place_ids=(),
    )
    # Empty slots
    slots = ParsedTravelSlots(
        where=[],
        what=[],
        who=[],
        vibe=[],
        clarification_needed=True,
    )
    sufficiency = mgr.evaluate_sufficiency(slots, probe_result, round_number=1)
    assert not sufficiency.is_sufficient
    # where has higher importance weight (1.0) than what (0.8)
    assert sufficiency.chosen_slot == "where"

    # Generated clarification contains region options
    clarification = mgr.create_clarification("where", slots, probe_result)
    assert clarification.slot == "where"
    assert clarification.question == "어느 지역으로 떠나고 싶으신가요?"
    assert len(clarification.options) == 3
    assert all(isinstance(opt, ClarificationOption) for opt in clarification.options)
    assert clarification.allow_free_text is True
    assert clarification.allow_skip is True


def test_single_region_cluster_does_not_ask_region() -> None:
    """Acceptance criterion: 후보가 한 지역에 몰려 있으면 지역을 묻지 않는다."""
    mgr = ClarificationManager()
    # All candidates clustered in SEOUL
    probe_result = ProbeResult(
        total_candidates=20,
        region_counts={"SEOUL": 20},
        category_counts={"HISTORIC_SITE": 10, "HANOK_CAFE": 10},
        region_entropy=0.0,
        category_entropy=1.0,
        top_regions=("SEOUL",),
        top_categories=("HISTORIC_SITE", "HANOK_CAFE"),
        candidate_place_ids=(),
    )
    slots = ParsedTravelSlots(where=[], what=[])
    sufficiency = mgr.evaluate_sufficiency(slots, probe_result, round_number=1)

    assert not sufficiency.is_sufficient
    # Must NOT ask where! Must ask what instead!
    assert sufficiency.chosen_slot == "what"


def test_specific_query_does_not_trigger_clarification() -> None:
    """Acceptance criterion: 구체적인 질문은 되묻기 없이 답한다."""
    mgr = ClarificationManager()
    probe_result = ProbeResult(
        total_candidates=10,
        region_counts={"SEOUL": 10},
        category_counts={"HISTORIC_SITE": 10},
        region_entropy=0.0,
        category_entropy=0.0,
        top_regions=("SEOUL",),
        top_categories=("HISTORIC_SITE",),
        candidate_place_ids=(),
    )
    # Specific query where both where and what are known
    slots = ParsedTravelSlots(
        where=["SEOUL"],
        what=["HISTORIC_SITE"],
        clarification_needed=False,
    )
    sufficiency = mgr.evaluate_sufficiency(
        slots, probe_result, round_number=1, is_specific_query=True
    )
    assert sufficiency.is_sufficient
    assert sufficiency.chosen_slot is None


def test_options_always_have_actual_candidates() -> None:
    """Acceptance criterion: 선택지마다 실제 후보가 있다."""
    mgr = ClarificationManager()
    probe_result = ProbeResult(
        total_candidates=15,
        region_counts={"JEJU": 10, "GANGWON": 5},
        category_counts={"GARDEN_ECOLOGY": 10, "HISTORIC_SITE": 5},
        region_entropy=0.92,
        category_entropy=0.92,
        top_regions=("JEJU", "GANGWON"),
        top_categories=("GARDEN_ECOLOGY", "HISTORIC_SITE"),
        candidate_place_ids=(),
    )
    slots = ParsedTravelSlots()
    clarification = mgr.create_clarification("where", slots, probe_result)

    # Generated options must only be JEJU and GANGWON (with actual counts)
    option_ids = [opt.id for opt in clarification.options]
    assert option_ids == ["JEJU", "GANGWON"]
    assert all(probe_result.region_counts.get(opt_id, 0) > 0 for opt_id in option_ids)


def test_max_rounds_upper_bound_answers_instead_of_looping() -> None:
    """Acceptance criterion: 상한에 닿으면 가정을 밝히고 답한다."""
    mgr = ClarificationManager(max_rounds=3)
    probe_result = ProbeResult(
        total_candidates=50,
        region_counts={"SEOUL": 25, "JEJU": 25},
        category_counts={"HISTORIC_SITE": 25, "HANOK_CAFE": 25},
        region_entropy=1.0,
        category_entropy=1.0,
        top_regions=("SEOUL", "JEJU"),
        top_categories=("HISTORIC_SITE", "HANOK_CAFE"),
        candidate_place_ids=(),
    )
    slots = ParsedTravelSlots()

    # Round 3 reaches max_rounds -> Must be sufficient!
    sufficiency = mgr.evaluate_sufficiency(slots, probe_result, round_number=3, max_rounds=3)
    assert sufficiency.is_sufficient
    assert sufficiency.reason == "MAX_ROUNDS_REACHED"
    assert sufficiency.chosen_slot is None


def test_merge_answer_option_click() -> None:
    """Acceptance criterion: 선택지 클릭은 파싱 없이 슬롯 채움."""
    mgr = ClarificationManager()
    slots = ParsedTravelSlots(where=[], what=[])

    updated = mgr.merge_answer(slots, asking_slot="where", selected_option_id="JEJU")
    assert "JEJU" in updated.where
    assert not updated.what


def test_merge_answer_free_text() -> None:
    """Acceptance criterion: 자유 입력은 '묻는 슬롯' 맥락으로 파싱."""
    mgr = ClarificationManager()
    slots = ParsedTravelSlots(where=[], what=[])

    # In the context of asking 'where', '전주 쪽으로 갈래' resolves region
    updated_where = mgr.merge_answer(slots, asking_slot="where", user_text="전주 쪽으로 갈래")
    assert any("JEONBUK" in r or "전북" in r or "전주" in r for r in updated_where.where)

    # In the context of asking 'what', '한옥카페 찾아줘' resolves category
    updated_what = mgr.merge_answer(slots, asking_slot="what", user_text="한옥카페 찾아줘")
    assert "HANOK_CAFE" in updated_what.what


def test_merge_answer_skip() -> None:
    """Acceptance criterion: '이대로 찾아줘' / 건너뛰기."""
    mgr = ClarificationManager()
    slots = ParsedTravelSlots(where=[], what=[])

    updated = mgr.merge_answer(slots, asking_slot="where", user_text="그냥 이대로 찾아줘")
    # Slot is not filled, stays clean
    assert updated.where == []


def test_planner_integration_with_clarification_loop() -> None:
    catalog = _make_mock_catalog()
    planner = QueryPlanner(
        catalog=catalog,
        enable_clarification_loop=True,
    )
    # A vague query that lacks region/category
    req = _make_request("여행지 추천해줘")
    proposal = planner.plan(req)

    # If vague, proposal creates CLARIFY_OR_SCOPE with Clarification contract
    assert proposal.route == "CLARIFY_OR_SCOPE"
    assert proposal.clarification is not None
    assert proposal.clarification.slot in ("where", "what")
    assert len(proposal.clarification.options) >= 2
    assert proposal.clarification.allow_skip is True


def test_production_clarification_policy_only_prompts_on_initial_question() -> None:
    from onmaru_ai.composition import _allow_initial_clarification
    from onmaru_ai.contracts.models import ConversationContext

    request = _make_request("여행지 추천해줘")
    assert _allow_initial_clarification(request)
    assert not _allow_initial_clarification(_make_request("이대로 찾아줘"))
    follow_up = request.model_copy(update={"conversation_context": ConversationContext(loop=1)})
    assert not _allow_initial_clarification(follow_up)
