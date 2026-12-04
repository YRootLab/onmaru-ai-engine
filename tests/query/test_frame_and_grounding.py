"""Unit tests for query slot frame contract, category mappings, and grounding (Issue #124)."""
from __future__ import annotations

import pytest

from onmaru_ai.contracts import (
    HardFilters,
    QueryFrame,
    SafeQueryRequest,
    SlotValue,
)
from onmaru_ai.query.categories import (
    DEFAULT_CATEGORY_ENTRIES,
    resolve_category_code,
)
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.frame import (
    build_query_frame,
    derive_hard_filters,
)
from onmaru_ai.query.grounding import (
    CatalogGrounder,
    trigram_similarity,
)
from onmaru_ai.query.interpretation import interpret


@pytest.fixture
def test_catalog() -> tuple[CatalogEntry, ...]:
    return (
        CatalogEntry(code="kr-11", kind="REGION", display_label="서울", synonyms=("서울시",)),
        CatalogEntry(code="kr-26", kind="REGION", display_label="부산", synonyms=("부산시",)),
        CatalogEntry(
            code="kr-45-jeonju", kind="REGION", display_label="전주", synonyms=("전주시",)
        ),
        CatalogEntry(code="p-gyeongbok", kind="PLACE", display_label="경복궁", region_code="kr-11"),
        CatalogEntry(code="p-deoksu", kind="PLACE", display_label="덕수궁", region_code="kr-11"),
        CatalogEntry(
            code="p-market-seoul", kind="PLACE", display_label="중앙시장", region_code="kr-11"
        ),
        CatalogEntry(
            code="p-market-busan", kind="PLACE", display_label="중앙시장", region_code="kr-26"
        ),
        *DEFAULT_CATEGORY_ENTRIES,
    )


def make_request(query: str, **context: object) -> SafeQueryRequest:
    return SafeQueryRequest.model_validate({
        "schemaVersion": "ai-safe-query.v1",
        "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
        "safeQuery": query,
        "confirmedContext": {
            "regionCode": None,
            "pinnedPlaceIds": [],
            "excludedPlaceIds": [],
            "lastConfirmedPlaceIds": [],
            **context,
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


def test_category_code_resolution() -> None:
    # Historic sites & palaces
    assert resolve_category_code("궁궐") == "HISTORIC_SITE"
    assert resolve_category_code("고궁") == "HISTORIC_SITE"
    assert resolve_category_code("유적지") == "HISTORIC_SITE"

    # Cafes and tea houses
    assert resolve_category_code("찻집") == "HANOK_CAFE"
    assert resolve_category_code("전통찻집") == "HANOK_CAFE"
    assert resolve_category_code("다원") == "HANOK_CAFE"

    # Stays
    assert resolve_category_code("한옥스테이") == "HANOK_STAY"
    assert resolve_category_code("고택스테이") == "HANOK_STAY"

    # Traditional markets
    assert resolve_category_code("전통시장") == "TRADITIONAL_MARKET"
    assert resolve_category_code("재래시장") == "TRADITIONAL_MARKET"

    # Unknown
    assert resolve_category_code("비트코인거래소") is None


def test_grounding_exact_and_ambiguous(test_catalog: tuple[CatalogEntry, ...]) -> None:
    grounder = CatalogGrounder(test_catalog)

    # 1. Exact match on unique place
    res_unique = grounder.ground("경복궁")
    assert res_unique.status == "RESOLVED"
    assert res_unique.primary_match is not None
    assert res_unique.primary_match.entry.code == "p-gyeongbok"

    # 2. Ambiguous match when multiple places share name across regions
    res_ambig = grounder.ground("중앙시장")
    assert res_ambig.status == "AMBIGUOUS"
    assert len(res_ambig.matches) == 2
    assert set(res_ambig.candidate_codes) == {"p-market-seoul", "p-market-busan"}

    # 3. Disambiguation with preferred region
    res_disambig = grounder.ground("중앙시장", preferred_region="kr-11")
    assert res_disambig.status == "RESOLVED"
    assert res_disambig.primary_match is not None
    assert res_disambig.primary_match.entry.code == "p-market-seoul"

    # 4. Category expression grounding
    res_cat = grounder.ground("궁궐")
    assert res_cat.status == "RESOLVED"
    assert res_cat.primary_match is not None
    assert res_cat.primary_match.entry.code == "HISTORIC_SITE"


def test_trigram_similarity() -> None:
    assert trigram_similarity("전주한옥마을", "전주한옥마을") == 1.0
    # Slight variation
    sim = trigram_similarity("전주한옥마을", "전주 한옥 마을")
    assert sim > 0.8
    # Completely different
    assert trigram_similarity("경복궁", "해운대해수욕장") == 0.0


def test_query_frame_schema_and_slots(test_catalog: tuple[CatalogEntry, ...]) -> None:
    req = make_request("전주에서 조용한 한옥 3곳")
    interp = interpret(req, test_catalog)
    frame = build_query_frame(req, test_catalog, interp)

    assert isinstance(frame, QueryFrame)
    assert frame.schema_version == "ai-query-frame.v1"
    assert frame.status in ("RESOLVED", "PARTIAL")

    # 9 slots must exist
    expected_slots = {"WHERE", "WHAT", "VIBE", "WHO", "WHEN", "HOW", "REF", "NOT", "PURPOSE"}
    assert set(frame.slots.keys()) == expected_slots

    vibe_slot = frame.get_slot("VIBE")
    assert vibe_slot is not None
    assert vibe_slot.status == "FILLED"
    assert "QUIET" in vibe_slot.values


def test_inferred_slots_never_used_as_hard_filters() -> None:
    """Verify acceptance criterion: INFERRED values are never used as hard filters."""
    # Construct a QueryFrame with both EXPLICIT and INFERRED slots
    explicit_where = SlotValue(
        name="WHERE",
        values=("kr-11",),
        source="USER_EXPLICIT",
        status="FILLED",
    )
    inferred_what = SlotValue(
        name="WHAT",
        values=("p-inferred-place",),
        source="INFERRED",
        confidence=0.5,
        status="FILLED",
    )
    inferred_not = SlotValue(
        name="NOT",
        values=("p-inferred-excluded",),
        source="INFERRED",
        confidence=0.5,
        status="FILLED",
    )

    frame = QueryFrame(
        schema_version="ai-query-frame.v1",
        status="RESOLVED",
        slots={
            "WHERE": explicit_where,
            "WHAT": inferred_what,
            "NOT": inferred_not,
            "VIBE": SlotValue(name="VIBE", status="EMPTY"),
            "WHO": SlotValue(name="WHO", status="EMPTY"),
            "WHEN": SlotValue(name="WHEN", status="EMPTY"),
            "HOW": SlotValue(name="HOW", status="EMPTY"),
            "REF": SlotValue(name="REF", status="EMPTY"),
            "PURPOSE": SlotValue(name="PURPOSE", status="EMPTY"),
        },
    )

    filters = derive_hard_filters(frame)
    assert isinstance(filters, HardFilters)

    # WHERE (USER_EXPLICIT) must be included
    assert filters.region_codes == ("kr-11",)

    # WHAT (INFERRED) must NOT be included in place_ids
    assert filters.place_ids is None

    # NOT (INFERRED) must NOT be included in excluded_place_ids
    assert filters.excluded_place_ids == ()


def test_composition_catalog_includes_categories() -> None:
    from onmaru_ai.composition import DEFAULT_CATALOG_ENTRIES

    categories = [e for e in DEFAULT_CATALOG_ENTRIES if e.kind == "CATEGORY"]
    assert len(categories) >= 12
    cat_codes = {e.code for e in categories}
    assert "HISTORIC_SITE" in cat_codes
    assert "HANOK_CAFE" in cat_codes
    assert "TRADITIONAL_MARKET" in cat_codes
    assert "HANOK_STAY" in cat_codes
