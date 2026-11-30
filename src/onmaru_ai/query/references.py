"""Multi-turn dialog context, reference resolution and topic shift detection (Issue #129)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from onmaru_ai.contracts.models import (
    ConversationContext,
    SafeQueryRequest,
)
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.interpretation import InterpretationError

ReferenceType = Literal[
    "DIRECT",
    "ORDINAL",
    "SIMILARITY",
    "REFINEMENT",
    "ALTERNATIVE",
    "COMPARE",
    "NONE",
]

# Patterns for various reference kinds in Korean
DIRECT_PATTERN = re.compile(
    r"(?:거기|이곳|여기|그곳|그\s*장소|방금\s*거|아까\s*거)"
    r"(?=$|\s|[\"'.,!?은는이가을를의에에서])"
)
ORDINAL_PATTERN = re.compile(
    r"(?:첫\s*번째|1번째|두\s*번째|2번째|세\s*번째|3번째|네\s*번째|4번째|다섯\s*번째|5번째|마지막)(?:\s*(?:곳|번째|장소))?"
)
ORDINAL_MAP: dict[str, int] = {
    "첫": 0,
    "1": 0,
    "두": 1,
    "2": 1,
    "세": 2,
    "3": 2,
    "네": 3,
    "4": 3,
    "다섯": 4,
    "5": 4,
    "마지막": -1,
}

SIMILARITY_PATTERN = re.compile(r"(?:비슷한|같은\s*느낌|그런\s*분위기|유사한)")
ALTERNATIVE_PATTERN = re.compile(
    r"(?:그거\s*말고|거기\s*말고|다른\s*(?:데|곳|장소)|새로운\s*곳|또\s*다른|이거\s*말고)"
)
COMPARE_PATTERN = re.compile(r"(?:비교|차이|어디가\s*더|둘\s*중|어느\s*쪽)")


@dataclass(frozen=True, slots=True)
class ReferenceMatch:
    ref_type: ReferenceType
    target_place_ids: tuple[str, ...]
    exclude_place_ids: tuple[str, ...]
    matched_text: str | None
    is_topic_shift: bool


class ReferenceResolver:
    """Resolves conversational references and detects topic shifts."""

    def __init__(self, catalog: tuple[CatalogEntry, ...] = ()) -> None:
        self._catalog = catalog
        self._catalog_map = {e.code: e for e in catalog}

    def detect_topic_shift(
        self,
        query: str,
        context: ConversationContext | None,
    ) -> bool:
        """Determines if user query abandons current conversation context."""
        if context is None or not context.need_state:
            return False

        # If query has reference markers, it's definitely NOT a topic shift
        if (
            DIRECT_PATTERN.search(query)
            or ORDINAL_PATTERN.search(query)
            or SIMILARITY_PATTERN.search(query)
            or ALTERNATIVE_PATTERN.search(query)
            or COMPARE_PATTERN.search(query)
            or re.search(r"말고|더\s|빼고|추가|바꿔", query)
        ):
            return False

        prev_where = context.need_state.get("where", ())
        if prev_where:
            # Check if query names an explicit different region without negation
            current_regions: list[str] = []
            for e in self._catalog:
                matches_region = e.display_label in query or any(s in query for s in e.synonyms)
                if e.kind == "REGION" and matches_region:
                    current_regions.append(e.code)

            if current_regions and not any(r in prev_where for r in current_regions):
                # Switched to a totally different region without referencing previous one
                return True

        return False

    def resolve(
        self,
        query: str,
        context: ConversationContext | None,
    ) -> ReferenceMatch:
        """Resolves reference in query given conversation context."""
        if context is None:
            return ReferenceMatch(
                ref_type="NONE",
                target_place_ids=(),
                exclude_place_ids=(),
                matched_text=None,
                is_topic_shift=False,
            )

        if self.detect_topic_shift(query, context):
            return ReferenceMatch(
                ref_type="NONE",
                target_place_ids=(),
                exclude_place_ids=(),
                matched_text=None,
                is_topic_shift=True,
            )

        # 1. Compare reference ("첫 번째랑 두 번째 비교")
        if COMPARE_PATTERN.search(query):
            ordinals = ORDINAL_PATTERN.findall(query)
            targets: list[str] = []
            for ord_str in ordinals:
                idx = self._parse_ordinal_index(ord_str)
                if idx is not None and 0 <= idx < len(context.last_results):
                    targets.append(context.last_results[idx].place_id)
            if len(targets) >= 2:
                return ReferenceMatch(
                    ref_type="COMPARE",
                    target_place_ids=tuple(targets[:2]),
                    exclude_place_ids=(),
                    matched_text=query,
                    is_topic_shift=False,
                )
            if len(context.last_results) >= 2:
                return ReferenceMatch(
                    ref_type="COMPARE",
                    target_place_ids=(
                        context.last_results[0].place_id,
                        context.last_results[1].place_id,
                    ),
                    exclude_place_ids=(),
                    matched_text=query,
                    is_topic_shift=False,
                )

        # 2. Ordinal reference ("두 번째 곳")
        ord_match = ORDINAL_PATTERN.search(query)
        if ord_match:
            ord_str = ord_match.group()
            idx = self._parse_ordinal_index(ord_str)
            if idx is not None:
                if idx == -1 and context.last_results:
                    return ReferenceMatch(
                        ref_type="ORDINAL",
                        target_place_ids=(context.last_results[-1].place_id,),
                        exclude_place_ids=(),
                        matched_text=ord_str,
                        is_topic_shift=False,
                    )
                if 0 <= idx < len(context.last_results):
                    return ReferenceMatch(
                        ref_type="ORDINAL",
                        target_place_ids=(context.last_results[idx].place_id,),
                        exclude_place_ids=(),
                        matched_text=ord_str,
                        is_topic_shift=False,
                    )
                # Requested ordinal index exceeds last_results count -> Clarify
                raise InterpretationError("AMBIGUOUS_TARGET")

        # 3. Direct reference ("거기", "이곳")
        direct_match = DIRECT_PATTERN.search(query)
        if direct_match:
            if context.last_results:
                return ReferenceMatch(
                    ref_type="DIRECT",
                    target_place_ids=(context.last_results[0].place_id,),
                    exclude_place_ids=(),
                    matched_text=direct_match.group(),
                    is_topic_shift=False,
                )
            if context.shown_place_ids:
                return ReferenceMatch(
                    ref_type="DIRECT",
                    target_place_ids=(context.shown_place_ids[-1],),
                    exclude_place_ids=(),
                    matched_text=direct_match.group(),
                    is_topic_shift=False,
                )

        # 4. Alternative reference ("다른 데 추천해줘", "거기 말고 다른 곳")
        if ALTERNATIVE_PATTERN.search(query):
            # Exclude already shown places and current results
            excludes = list(
                dict.fromkeys(
                    list(context.shown_place_ids)
                    + [r.place_id for r in context.last_results]
                )
            )
            return ReferenceMatch(
                ref_type="ALTERNATIVE",
                target_place_ids=(),
                exclude_place_ids=tuple(excludes),
                matched_text=query,
                is_topic_shift=False,
            )

        # 5. Similarity reference ("아까 거랑 비슷한 곳")
        if SIMILARITY_PATTERN.search(query):
            target = (
                context.last_results[0].place_id
                if context.last_results
                else (context.shown_place_ids[-1] if context.shown_place_ids else None)
            )
            sim_excludes: tuple[str, ...] = (target,) if target else ()
            return ReferenceMatch(
                ref_type="SIMILARITY",
                target_place_ids=(target,) if target else (),
                exclude_place_ids=sim_excludes,
                matched_text=query,
                is_topic_shift=False,
            )

        # 6. Refinement reference ("더 조용한 곳", "아이랑 가기 좋은 곳으로")
        if re.search(r"더\s|빼고|추가|바꿔|수정", query):
            return ReferenceMatch(
                ref_type="REFINEMENT",
                target_place_ids=(),
                exclude_place_ids=(),
                matched_text=query,
                is_topic_shift=False,
            )

        return ReferenceMatch(
            ref_type="NONE",
            target_place_ids=(),
            exclude_place_ids=(),
            matched_text=None,
            is_topic_shift=False,
        )

    def _parse_ordinal_index(self, ord_str: str) -> int | None:
        for prefix, idx in ORDINAL_MAP.items():
            if prefix in ord_str:
                return idx
        return None

    def apply_context_to_request(
        self,
        request: SafeQueryRequest,
    ) -> SafeQueryRequest:
        """Applies conversation context to update request bounds, filters and pinned targets."""
        context = request.conversation_context
        if context is None:
            return request

        ref_match = self.resolve(request.safe_query, context)

        if ref_match.is_topic_shift:
            # Topic shift: do not inherit previous needs or exclusions
            return request

        updated_excluded = list(request.authority_bounds.filters.excluded_place_ids)
        for p in ref_match.exclude_place_ids:
            if p not in updated_excluded:
                updated_excluded.append(p)

        updated_pinned = list(request.authority_bounds.filters.pinned_place_ids)
        for p in ref_match.target_place_ids:
            if p not in updated_pinned:
                updated_pinned.append(p)

        updated_filters = request.authority_bounds.filters.model_copy(
            update={
                "excluded_place_ids": tuple(updated_excluded),
                "pinned_place_ids": tuple(updated_pinned),
            }
        )

        updated_bounds = request.authority_bounds.model_copy(
            update={"filters": updated_filters}
        )

        # If previous region is available and not modified, retain it in confirmedContext
        updated_confirmed = request.confirmed_context.model_copy()
        if (
            not request.confirmed_context.region_code
            and "where" in context.need_state
            and context.need_state["where"]
        ):
            updated_confirmed = updated_confirmed.model_copy(
                update={"region_code": context.need_state["where"][0]}
            )

        if ref_match.target_place_ids:
            updated_confirmed = updated_confirmed.model_copy(
                update={"last_confirmed_place_ids": ref_match.target_place_ids}
            )

        return request.model_copy(
            update={
                "authority_bounds": updated_bounds,
                "confirmed_context": updated_confirmed,
            }
        )
