"""Unit tests for conversation context, reference resolution and topic shift (Issue #129)."""
from __future__ import annotations

import pytest

from onmaru_ai.contracts.models import (
    ConversationContext,
    LastResultPlace,
    SafeQueryRequest,
)
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.interpretation import InterpretationError
from onmaru_ai.query.planner import QueryPlanner
from onmaru_ai.query.references import ReferenceResolver


def _make_catalog() -> tuple[CatalogEntry, ...]:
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
            code="p-busan-1",
            display_label="해운대",
            region_code="BUSAN",
            category_code="GARDEN_ECOLOGY",
            kind="PLACE",
            status="ACTIVE",
        ),
        CatalogEntry(
            code="reg-seoul",
            display_label="서울",
            synonyms=("한양", "서울시"),
            kind="REGION",
            status="ACTIVE",
        ),
        CatalogEntry(
            code="reg-busan",
            display_label="부산",
            synonyms=("부산시",),
            kind="REGION",
            status="ACTIVE",
        ),
    )


def _make_context() -> ConversationContext:
    return ConversationContext(
        need_state={"where": ("SEOUL",), "what": ("HISTORIC_SITE",)},
        last_results=(
            LastResultPlace(place_id="p-seoul-1", name="경복궁", region_code="SEOUL"),
            LastResultPlace(place_id="p-seoul-2", name="창덕궁", region_code="SEOUL"),
        ),
        shown_place_ids=("p-seoul-1", "p-seoul-2"),
        loop=1,
    )


def _make_request(query: str, context: ConversationContext | None = None) -> SafeQueryRequest:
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
        "conversationContext": context.model_dump(mode="json", by_alias=True) if context else None,
    })


def test_direct_reference_resolves_last_result() -> None:
    catalog = _make_catalog()
    resolver = ReferenceResolver(catalog=catalog)
    ctx = _make_context()

    match = resolver.resolve("거기 설명해줘", ctx)
    assert match.ref_type == "DIRECT"
    assert match.target_place_ids == ("p-seoul-1",)
    assert match.is_topic_shift is False


def test_ordinal_reference_resolves_index() -> None:
    catalog = _make_catalog()
    resolver = ReferenceResolver(catalog=catalog)
    ctx = _make_context()

    # First place
    match1 = resolver.resolve("첫 번째 곳 어때?", ctx)
    assert match1.ref_type == "ORDINAL"
    assert match1.target_place_ids == ("p-seoul-1",)

    # Second place
    match2 = resolver.resolve("두 번째 장소 설명해줘", ctx)
    assert match2.ref_type == "ORDINAL"
    assert match2.target_place_ids == ("p-seoul-2",)

    # Last place
    match_last = resolver.resolve("마지막 곳 알려줘", ctx)
    assert match_last.ref_type == "ORDINAL"
    assert match_last.target_place_ids == ("p-seoul-2",)


def test_ordinal_out_of_bounds_triggers_clarification() -> None:
    catalog = _make_catalog()
    resolver = ReferenceResolver(catalog=catalog)
    ctx = _make_context()  # only 2 places in last_results

    with pytest.raises(InterpretationError) as exc_info:
        resolver.resolve("세 번째 곳 설명해줘", ctx)
    assert exc_info.value.reason == "AMBIGUOUS_TARGET"


def test_alternative_reference_excludes_shown_places() -> None:
    catalog = _make_catalog()
    resolver = ReferenceResolver(catalog=catalog)
    ctx = _make_context()

    match = resolver.resolve("그거 말고 다른 데 추천해줘", ctx)
    assert match.ref_type == "ALTERNATIVE"
    assert "p-seoul-1" in match.exclude_place_ids
    assert "p-seoul-2" in match.exclude_place_ids


def test_compare_reference_resolves_two_places() -> None:
    catalog = _make_catalog()
    resolver = ReferenceResolver(catalog=catalog)
    ctx = _make_context()

    match = resolver.resolve("첫 번째랑 두 번째 비교해줘", ctx)
    assert match.ref_type == "COMPARE"
    assert match.target_place_ids == ("p-seoul-1", "p-seoul-2")


def test_topic_shift_detection_and_need_state_isolation() -> None:
    catalog = _make_catalog()
    resolver = ReferenceResolver(catalog=catalog)
    ctx = _make_context()  # Previous need: where=["SEOUL"]

    # 1. Switched to Busan directly without reference -> Topic shift detected!
    match = resolver.resolve("부산 여행지 추천해줘", ctx)
    assert match.is_topic_shift is True

    # 2. Refinement ("서울 말고 부산") -> Topic shift NOT detected
    match_refine = resolver.resolve("서울 말고 부산으로 바꿔줘", ctx)
    assert match_refine.is_topic_shift is False
    assert match_refine.ref_type == "REFINEMENT"


def test_planner_integrates_reference_resolution() -> None:
    catalog = _make_catalog()
    planner = QueryPlanner(catalog=catalog)
    ctx = _make_context()

    # Query with direct reference: "거기 이야기 들려줘"
    req = _make_request("거기 이야기 들려줘", ctx)
    proposal = planner.plan(req)

    assert "p-seoul-1" in proposal.question_frame.target_place_ids
    assert proposal.question_frame.operation == "EXPLAIN"


def test_backward_compatibility_without_conversation_context() -> None:
    catalog = _make_catalog()
    planner = QueryPlanner(catalog=catalog)

    # Standard query with context=None
    req = _make_request("경복궁 설명해줘", context=None)
    proposal = planner.plan(req)

    assert proposal.route in ("LEXICAL_ONLY", "SQL_ONLY", "SQL_PLUS_RETRIEVAL")
    assert "p-seoul-1" in proposal.question_frame.target_place_ids
