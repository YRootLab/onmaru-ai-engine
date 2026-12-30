"""Unit tests for LLM structured query parser, grounding, and shadow mode (Issue #126)."""
from __future__ import annotations

from typing import Any

from onmaru_ai.contracts.models import SafeQueryRequest
from onmaru_ai.query.categories import DEFAULT_CATEGORY_ENTRIES
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.llm_parser import (
    LLMParseResult,
    LLMQueryParser,
    LLMQueryParserConfig,
)
from onmaru_ai.query.planner import QueryPlanner

TEST_CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(code="SEOUL", kind="REGION", display_label="서울", synonyms=("서울시",)),
    CatalogEntry(code="BUSAN", kind="REGION", display_label="부산"),
    CatalogEntry(code="JEONJU", kind="REGION", display_label="전주"),
    CatalogEntry(code="p1", kind="PLACE", display_label="경복궁", region_code="SEOUL"),
    CatalogEntry(code="p2", kind="PLACE", display_label="전주한옥마을", region_code="JEONJU"),
    CatalogEntry(code="p3", kind="PLACE", display_label="해운대", region_code="BUSAN"),
    *DEFAULT_CATEGORY_ENTRIES,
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
    })


def test_llm_parser_schema_and_grounding() -> None:
    parser = LLMQueryParser(catalog=TEST_CATALOG)
    req = _make_request("서울 종로구 쪽에 조용한 한옥 카페 추천해줘")
    res = parser.parse(req)

    assert isinstance(res, LLMParseResult)
    assert res.is_fallback is False
    assert "WHERE" in res.frame.slots
    assert "SEOUL" in res.frame.slots["WHERE"].values
    assert "WHAT" in res.frame.slots
    assert "HANOK_CAFE" in res.frame.slots["WHAT"].values


def test_llm_never_invents_unverified_ids() -> None:
    # Simulate LLM outputting a hallucinated place ID directly
    def fake_llm(**kwargs: Any) -> dict[str, Any]:
        return {
            "where": ["서울", "존재하지않는외계도시"],
            "what": ["한옥"],
            "ref": ["가짜장소ID-123456"],
            "not_conditions": ["가짜제외ID-9999"],
            "is_travel_query": True,
            "clarification_needed": False,
        }

    parser = LLMQueryParser(
        catalog=TEST_CATALOG,
        llm_caller=fake_llm,
    )
    req = _make_request("서울 한옥 추천해줘")
    res = parser.parse(req)

    # Invariant: Hard substrings that were NOT in query text are dropped!
    # "존재하지않는외계도시", "가짜장소ID-123456" were not in query, so they are purged.
    assert "가짜장소ID-123456" not in res.frame.slots["REF"].values
    assert "가짜제외ID-9999" not in res.frame.slots["NOT"].values
    # Only valid catalog grounded ID can exist
    for r in res.frame.slots["WHERE"].values:
        assert r in ("SEOUL", "BUSAN", "JEONJU")


def test_llm_parser_fallback_on_error() -> None:
    def broken_llm(**kwargs: Any) -> dict[str, Any]:
        raise TimeoutError("LLM call timed out after 1.5s")

    parser = LLMQueryParser(
        catalog=TEST_CATALOG,
        llm_caller=broken_llm,
    )
    req = _make_request("서울 경복궁 주소 알려줘")
    res = parser.parse(req)

    assert res.is_fallback is True
    # Falls back to rule frame seamlessly
    assert "WHERE" in res.frame.slots


def test_shadow_mode_versus_active_mode() -> None:
    # 1. Shadow mode: plan uses rule frame, logs llm metadata
    shadow_parser = LLMQueryParser(
        catalog=TEST_CATALOG,
        config=LLMQueryParserConfig(shadow_mode=True),
    )
    planner = QueryPlanner(catalog=TEST_CATALOG, llm_parser=shadow_parser)
    req = _make_request("서울 경복궁 주소 알려줘")
    plan = planner.plan(req)

    assert plan.step_summary is not None
    assert plan.step_summary.llm_used is True
    assert plan.step_summary.versions is not None
    assert plan.step_summary.versions.prompt_version == "query-slots.v1"
    raw_res = shadow_parser.parse(req)
    assert raw_res.duration_ms >= 0.0

    # 2. Active mode: plan uses merged grounded filters
    active_parser = LLMQueryParser(
        catalog=TEST_CATALOG,
        config=LLMQueryParserConfig(shadow_mode=False),
    )
    active_planner = QueryPlanner(catalog=TEST_CATALOG, llm_parser=active_parser)
    active_plan = active_planner.plan(req)
    assert active_plan.route in ("SQL_ONLY", "HYBRID", "LEXICAL_ONLY")


def test_few_shot_queries_parsing_accuracy() -> None:
    parser = LLMQueryParser(catalog=TEST_CATALOG)
    queries = [
        ("아이랑 갈만한 전주 한옥마을 산책 코스 알려줘 시장은 빼고", "JEONJU"),
        ("부산 바닷가 근처에 북적이지 않는 곳 어디 있어 해운대 말고", "BUSAN"),
    ]
    for q, expected_region in queries:
        req = _make_request(q)
        res = parser.parse(req)
        assert res.is_fallback is False
        assert expected_region in res.frame.slots["WHERE"].values


def test_active_parser_keeps_walk_scope_when_model_omits_seoul() -> None:
    parser = LLMQueryParser(
        catalog=TEST_CATALOG,
        config=LLMQueryParserConfig(shadow_mode=False),
        llm_caller=lambda **_: {"where": [], "what": ["한옥"], "is_travel_query": True},
    )
    planner = QueryPlanner(catalog=TEST_CATALOG, llm_parser=parser)
    plan = planner.plan(_make_request("비오는날 조용한 한옥 산책하고싶어 서울쪽이면 좋아."))
    assert plan.step_summary is not None and plan.step_summary.llm_used
    assert plan.proposed_filters.region_codes == ("SEOUL",)
    assert plan.proposed_filters.category_codes == ("HANOK", "HISTORIC_SITE")
    cafe = planner.plan(_make_request("서울 한옥 카페 추천해줘"))
    assert cafe.proposed_filters.category_codes == ("HANOK_CAFE",)
