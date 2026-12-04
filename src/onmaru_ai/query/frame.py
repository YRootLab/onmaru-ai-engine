"""Travel needs 9-slot frame builder and grounding integration (Issue #124)."""
from __future__ import annotations

import re
from typing import Final

from onmaru_ai.contracts.models import (
    FrameInterpretationStatus,
    HardFilters,
    QueryFrame,
    SafeQueryRequest,
    SlotSource,
    SlotStatus,
    SlotValue,
)
from onmaru_ai.contracts.vocabulary import ConceptCode
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.grounding import CatalogGrounder
from onmaru_ai.query.interpretation import Interpretation
from onmaru_ai.query.normalization import OUT_OF_SCOPE, SENSITIVE, normalize_query

CHITCHAT_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(?:안녕|안녕하세요|반가워|반갑습니다|하이|hi|hello|고마워|감사합니다|수고|누구야|뭐해)\W*$",
    re.IGNORECASE,
)

SLOT_CONCEPT_MAPPINGS: Final[dict[str, frozenset[ConceptCode]]] = {
    "VIBE": frozenset({
        ConceptCode.QUIET,
        ConceptCode.QUIETNESS,
        ConceptCode.LIVELY,
    }),
    "WHO": frozenset({
        ConceptCode.FAMILY,
        ConceptCode.FAMILY_SUITABILITY,
        ConceptCode.COUPLE,
        ConceptCode.SOLO,
        ConceptCode.FRIENDS,
    }),
    "HOW": frozenset({
        ConceptCode.WALKABLE,
        ConceptCode.ACCESSIBILITY,
    }),
    "PURPOSE": frozenset({
        ConceptCode.HISTORY,
        ConceptCode.HISTORICAL_SIGNIFICANCE,
        ConceptCode.ARCHITECTURE,
        ConceptCode.CULTURAL_PRACTICE,
        ConceptCode.VISIT_POINT,
        ConceptCode.INDEPENDENCE_MOVEMENT,
        ConceptCode.JOSEON_PERIOD,
        ConceptCode.TRADITIONAL_MARKET,
        ConceptCode.HANOK,
        ConceptCode.K_CONTENT,
    }),
}


class FrameBuilder:
    """Constructs the 9-slot travel needs frame deterministically from query interpretation."""

    def __init__(self, catalog: tuple[CatalogEntry, ...]) -> None:
        self._catalog = catalog
        self._grounder = CatalogGrounder(catalog)

    def build_frame(
        self,
        request: SafeQueryRequest,
        interpretation: Interpretation | None = None,
    ) -> QueryFrame:
        """Builds a 9-slot QueryFrame from request and interpretation."""
        query_text = normalize_query(request.safe_query)

        # 1. Check chitchat, sensitive, out of scope
        if not query_text or CHITCHAT_PATTERN.match(query_text):
            return self._empty_frame("CHITCHAT")
        if SENSITIVE.search(query_text):
            return self._empty_frame("INVALID")
        if OUT_OF_SCOPE.search(query_text):
            return self._empty_frame("UNSUPPORTED")

        # 2. Extract slot values
        slots: dict[str, SlotValue] = {}

        # WHERE slot
        where_values: list[str] = []
        where_source: SlotSource = "DEFAULT"
        where_status: SlotStatus = "EMPTY"

        # Check confirmed context first
        if request.confirmed_context.region_code:
            where_values.append(request.confirmed_context.region_code)
            where_source = "PREVIOUS_TURN"
            where_status = "FILLED"

        if interpretation and interpretation.filters.region_codes:
            for r in interpretation.filters.region_codes:
                if r not in where_values:
                    where_values.append(r)
            where_source = "USER_EXPLICIT"
            where_status = "FILLED"

        slots["WHERE"] = SlotValue(
            name="WHERE",
            values=tuple(where_values),
            source=where_source if where_values else "DEFAULT",
            confidence=1.0 if where_values else 0.0,
            status=where_status if where_values else "EMPTY",
        )

        # WHAT slot (place targets)
        what_values: list[str] = []
        what_status: SlotStatus = "EMPTY"
        what_source: SlotSource = "DEFAULT"

        if interpretation and interpretation.targets:
            what_values.extend(interpretation.targets)
            what_source = "USER_EXPLICIT"
            what_status = "FILLED"
        elif request.confirmed_context.last_confirmed_place_ids:
            what_values.extend(request.confirmed_context.last_confirmed_place_ids)
            what_source = "PREVIOUS_TURN"
            what_status = "FILLED"

        slots["WHAT"] = SlotValue(
            name="WHAT",
            values=tuple(what_values),
            source=what_source if what_values else "DEFAULT",
            confidence=1.0 if what_values else 0.0,
            status=what_status if what_values else "EMPTY",
        )

        # NOT slot (negative concepts / excluded places)
        not_values: list[str] = []
        if interpretation:
            not_values.extend(str(c) for c in interpretation.negative)
            not_values.extend(interpretation.filters.excluded_place_ids)
        if request.confirmed_context.excluded_place_ids:
            for exp in request.confirmed_context.excluded_place_ids:
                if exp not in not_values:
                    not_values.append(exp)

        slots["NOT"] = SlotValue(
            name="NOT",
            values=tuple(not_values),
            source="USER_EXPLICIT" if not_values else "DEFAULT",
            confidence=1.0 if not_values else 0.0,
            status="FILLED" if not_values else "EMPTY",
        )

        # Concepts mapping to VIBE, WHO, HOW, PURPOSE
        pos_concepts = set(interpretation.positive) if interpretation else set()

        for slot_name, codes in SLOT_CONCEPT_MAPPINGS.items():
            matched = [str(c) for c in pos_concepts if c in codes]
            slots[slot_name] = SlotValue(
                name=slot_name,
                values=tuple(matched),
                source="USER_EXPLICIT" if matched else "DEFAULT",
                confidence=1.0 if matched else 0.0,
                status="FILLED" if matched else "EMPTY",
            )

        # WHEN slot (day trip / temporal)
        slots["WHEN"] = SlotValue(
            name="WHEN",
            values=(),
            source="DEFAULT",
            confidence=0.0,
            status="EMPTY",
        )

        # REF slot (reference/pronoun)
        slots["REF"] = SlotValue(
            name="REF",
            values=(),
            source="DEFAULT",
            confidence=0.0,
            status="EMPTY",
        )

        # Overall status determination
        overall_status: FrameInterpretationStatus = "RESOLVED"
        if interpretation and interpretation.is_partial:
            overall_status = "PARTIAL"

        return QueryFrame(
            schema_version="ai-query-frame.v1",
            status=overall_status,
            slots=slots,
        )

    def _empty_frame(self, status: FrameInterpretationStatus) -> QueryFrame:
        slot_names = ("WHERE", "WHAT", "VIBE", "WHO", "WHEN", "HOW", "REF", "NOT", "PURPOSE")
        slots = {
            name: SlotValue(name=name, values=(), source="DEFAULT", confidence=0.0, status="EMPTY")
            for name in slot_names
        }
        return QueryFrame(
            schema_version="ai-query-frame.v1",
            status=status,
            slots=slots,
        )


def build_query_frame(
    request: SafeQueryRequest,
    catalog: tuple[CatalogEntry, ...],
    interpretation: Interpretation | None = None,
) -> QueryFrame:
    """Helper function to build a QueryFrame."""
    return FrameBuilder(catalog).build_frame(request, interpretation)


def derive_hard_filters(
    frame: QueryFrame,
    base_filters: HardFilters | None = None,
) -> HardFilters:
    """Derive hard filters from QueryFrame, guaranteeing INFERRED values are never used."""
    return frame.to_hard_filters(base_filters)
