"""Clarification loop: sufficiency evaluation, question selection,
templates and answer merging (Issue #127).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from onmaru_ai.contracts.models import (
    Clarification,
    ClarificationOption,
)
from onmaru_ai.contracts.vocabulary import ClarificationQuestionCode
from onmaru_ai.query.categories import resolve_category_code
from onmaru_ai.query.llm_parser import ParsedTravelSlots

if TYPE_CHECKING:
    from onmaru_ai.retrieval.probe import ProbeResult

SLOT_IMPORTANCE: dict[str, float] = {
    "where": 1.0,
    "what": 0.8,
    "who": 0.5,
    "vibe": 0.4,
    "when": 0.3,
}

MIN_GAIN_THRESHOLD: float = 0.20
MAX_ROUNDS_DEFAULT: int = 3

REGION_LABELS: dict[str, str] = {
    "SEOUL": "서울",
    "JEJU": "제주",
    "GANGWON": "강원",
    "GYEONGGI": "경기",
    "BUSAN": "부산",
    "JEONBUK": "전주/전북",
    "GYEONGJU": "경주/경북",
    "INCHEON": "인천",
    "CHUNGCHEONG": "충청",
    "JEOLLA": "전라",
    "GYEONGSANG": "경상",
    "KR-11": "서울",
    "KR-41": "경기",
    "KR-42": "강원",
    "KR-45": "전북",
    "KR-47": "경북",
    "KR-49": "제주",
}

CATEGORY_LABELS: dict[str, str] = {
    "HISTORIC_SITE": "고궁·유적지",
    "HANOK_CAFE": "전통찻집·한옥카페",
    "HANOK_STAY": "한옥숙소·스테이",
    "TRADITIONAL_MARKET": "전통시장",
    "CULTURE_ART": "박물관·미술관",
    "HANOK_EXPERIENCE": "전통문화체험",
    "TRADITIONAL_FOOD": "전통음식·맛집",
    "GARDEN_ECOLOGY": "정원·생태공원",
    "LOCAL_SCENE": "전통마을·골목길",
}

QUESTION_TEMPLATES: dict[str, str] = {
    "where": "어느 지역으로 떠나고 싶으신가요?",
    "what": "어떤 종류의 여행지를 찾으시나요?",
    "who": "누구와 함께하는 여행인가요?",
    "vibe": "어떤 분위기를 선호하시나요?",
    "when": "언제 떠나실 계획인가요?",
}

WHO_OPTIONS: tuple[ClarificationOption, ...] = (
    ClarificationOption(id="SOLO", label="혼자"),
    ClarificationOption(id="COUPLE", label="연인/배우자"),
    ClarificationOption(id="FAMILY", label="가족(아이/부모님)"),
    ClarificationOption(id="FRIENDS", label="친구"),
)

VIBE_OPTIONS: tuple[ClarificationOption, ...] = (
    ClarificationOption(id="QUIET", label="고즈넉하고 조용한"),
    ClarificationOption(id="LIVELY", label="활기차고 볼거리 많은"),
    ClarificationOption(id="NATURE", label="자연과 어우러진"),
    ClarificationOption(id="HISTORICAL", label="역사와 유래가 깊은"),
)

SKIP_PATTERN = re.compile(r"이대로|그냥|상관없|아무거나|패스|건너뛰")


def get_region_label(code: str) -> str:
    clean = code.upper().replace("REGION_", "")
    return REGION_LABELS.get(clean, REGION_LABELS.get(code.upper(), code))


def get_category_label(code: str) -> str:
    return CATEGORY_LABELS.get(code.upper(), code)


def generate_preface(slots: ParsedTravelSlots, query_text: str = "") -> str:
    """Generate preface text summarizing what was understood so far."""
    parts: list[str] = []
    if slots.who:
        who_joined = ", ".join(slots.who)
        parts.append(f"{who_joined}와(과) 함께")
    if slots.vibe:
        vibe_joined = ", ".join(slots.vibe)
        parts.append(f"{vibe_joined} 분위기의")
    if slots.what:
        what_joined = ", ".join(slots.what)
        parts.append(f"{what_joined} 중심")
    if slots.purpose:
        purpose_joined = ", ".join(slots.purpose)
        parts.append(f"{purpose_joined} 목적")

    if parts:
        return f"이해한 내용: {' '.join(parts)} 여정을 찾고 계시는군요."
    if query_text.strip():
        return f"이해한 내용: '{query_text.strip()}' 관련 알맞은 여행지를 제안해 드릴게요."
    return "이해한 내용: 맞춤형 여행 여정을 계획해 드릴게요."


@dataclass(frozen=True, slots=True)
class SufficiencyResult:
    is_sufficient: bool
    chosen_slot: str | None
    reason: str
    gains: dict[str, float]


class ClarificationManager:
    """Manages sufficiency evaluation, question selection, templates and answer merging."""

    def __init__(
        self,
        *,
        slot_importance: dict[str, float] | None = None,
        min_gain_threshold: float = MIN_GAIN_THRESHOLD,
        max_rounds: int = MAX_ROUNDS_DEFAULT,
    ) -> None:
        self._importance = slot_importance or SLOT_IMPORTANCE
        self._min_gain = min_gain_threshold
        self._max_rounds = max_rounds

    def evaluate_sufficiency(
        self,
        slots: ParsedTravelSlots,
        probe: ProbeResult,
        *,
        round_number: int = 1,
        max_rounds: int | None = None,
        is_specific_query: bool = False,
    ) -> SufficiencyResult:
        """Determines whether current slots provide sufficient information to proceed."""
        max_r = max_rounds or self._max_rounds

        # 1. Hard bound: reached max clarification rounds
        if round_number >= max_r:
            return SufficiencyResult(
                is_sufficient=True,
                chosen_slot=None,
                reason="MAX_ROUNDS_REACHED",
                gains={},
            )

        # 2. Query already specifically targeted (e.g. specific place or region named)
        if is_specific_query or (slots.where and (slots.what or slots.purpose)):
            return SufficiencyResult(
                is_sufficient=True,
                chosen_slot=None,
                reason="SPECIFIC_QUERY",
                gains={},
            )

        # 3. Candidate pool too small to meaningfully discriminate
        if probe.total_candidates <= 3:
            return SufficiencyResult(
                is_sufficient=True,
                chosen_slot=None,
                reason="LOW_CANDIDATE_COUNT",
                gains={},
            )

        # 4. Calculate expected uncertainty reduction gain per empty slot
        gains: dict[str, float] = {}

        # Slot: WHERE (search distance)
        if not slots.where:
            # Check if candidates are clustered in a single region
            is_single_region_cluster = (
                len(probe.region_counts) <= 1
                or probe.region_entropy < 0.20
            )
            if is_single_region_cluster:
                # Do not ask region if candidates are clustered in one region
                gains["where"] = 0.0
            else:
                gains["where"] = round(
                    probe.region_entropy * self._importance.get("where", 1.0), 4
                )

        # Slot: WHAT (category)
        if not slots.what:
            gains["what"] = round(
                probe.category_entropy * self._importance.get("what", 0.8), 4
            )

        # Slot: WHO
        if not slots.who and not slots.where:
            # Only consider social context if region is also unknown
            gains["who"] = round(0.40 * self._importance.get("who", 0.5), 4)

        # Slot: VIBE
        if not slots.vibe:
            gains["vibe"] = round(0.35 * self._importance.get("vibe", 0.4), 4)

        if not gains:
            return SufficiencyResult(
                is_sufficient=True,
                chosen_slot=None,
                reason="ALL_SLOTS_FILLED",
                gains=gains,
            )

        max_slot = max(gains, key=lambda s: gains[s])
        max_gain = gains[max_slot]

        if max_gain < self._min_gain:
            return SufficiencyResult(
                is_sufficient=True,
                chosen_slot=None,
                reason="GAIN_BELOW_THRESHOLD",
                gains=gains,
            )

        return SufficiencyResult(
            is_sufficient=False,
            chosen_slot=max_slot,
            reason="UNCERTAINTY_REDUCTION",
            gains=gains,
        )

    def create_clarification(
        self,
        slot: str,
        slots: ParsedTravelSlots,
        probe: ProbeResult,
        *,
        query_text: str = "",
        round_number: int = 1,
        max_rounds: int | None = None,
    ) -> Clarification:
        """Create a data-backed Clarification model for the selected slot."""
        options: list[ClarificationOption] = []
        max_r = max_rounds or self._max_rounds

        if slot == "where":
            for reg in probe.top_regions[:4]:
                count = probe.region_counts.get(reg, 0)
                if count > 0:
                    label = get_region_label(reg)
                    options.append(ClarificationOption(id=reg, label=label))
            if not options:
                # Fallback to general regions
                for reg, label in (("SEOUL", "서울"), ("JEJU", "제주"), ("GANGWON", "강원")):
                    options.append(ClarificationOption(id=reg, label=label))

        elif slot == "what":
            for cat in probe.top_categories[:4]:
                count = probe.category_counts.get(cat, 0)
                if count > 0:
                    label = get_category_label(cat)
                    options.append(ClarificationOption(id=cat, label=label))
            if not options:
                fallback_cats = (
                    ("HISTORIC_SITE", "고궁·유적지"),
                    ("HANOK_CAFE", "전통찻집"),
                    ("HANOK_STAY", "한옥숙소"),
                )
                for cat, label in fallback_cats:
                    options.append(ClarificationOption(id=cat, label=label))

        elif slot == "who":
            options.extend(WHO_OPTIONS)
        elif slot == "vibe":
            options.extend(VIBE_OPTIONS)
        else:
            options.append(ClarificationOption(id="DEFAULT", label="추천대로 진행"))

        preface = generate_preface(slots, query_text)
        question = QUESTION_TEMPLATES.get(slot, "원하시는 조건을 선택해 주세요.")

        return Clarification(
            reason="AMBIGUOUS_TARGET",
            question_code=ClarificationQuestionCode.CHOOSE_TARGET,
            slot=slot,
            preface=preface,
            question=question,
            options=tuple(options[:4]),
            allow_free_text=True,
            allow_skip=True,
            round=round_number,
            max_rounds=max_r,
        )

    def merge_answer(
        self,
        slots: ParsedTravelSlots,
        asking_slot: str,
        *,
        selected_option_id: str | None = None,
        user_text: str | None = None,
    ) -> ParsedTravelSlots:
        """Merges user response back into ParsedTravelSlots.

        Option clicks fill directly without LLM parsing. Free text is parsed
        in the context of the asking slot.
        """
        updated = slots.model_copy(deep=True)

        # 1. Option click: directly fill slot
        if selected_option_id:
            val = str(selected_option_id).strip()
            if asking_slot == "where" and val not in updated.where:
                updated.where.append(val)
            elif asking_slot == "what" and val not in updated.what:
                updated.what.append(val)
            elif asking_slot == "who" and val not in updated.who:
                updated.who.append(val)
            elif asking_slot == "vibe" and val not in updated.vibe:
                updated.vibe.append(val)
            elif asking_slot == "when" and val not in updated.when:
                updated.when.append(val)
            return updated

        # 2. Free text input
        if not user_text:
            return updated

        text = user_text.strip()
        if not text:
            return updated

        # 3. Skip / "이대로 찾아줘"
        if SKIP_PATTERN.search(text):
            return updated

        # 4. Contextual slot filling
        if asking_slot == "where":
            # Map standard Korean region names
            for code, name in REGION_LABELS.items():
                if name in text:
                    clean_code = code.replace("REGION_", "")
                    if clean_code not in updated.where:
                        updated.where.append(clean_code)
            if not updated.where:
                updated.where.append(text)

        elif asking_slot == "what":
            cat_code = resolve_category_code(text)
            if not cat_code:
                from onmaru_ai.query.categories import CATEGORY_EXPRESSION_MAPPINGS
                for expr, code in sorted(
                    CATEGORY_EXPRESSION_MAPPINGS.items(), key=lambda x: -len(x[0])
                ):
                    if expr in text:
                        cat_code = code
                        break
            if cat_code and cat_code not in updated.what:
                updated.what.append(cat_code)
            else:
                updated.what.append(text)

        elif asking_slot == "who":
            couple_terms = ("연인", "커플", "데이트", "남자친구", "여자친구", "남편", "아내")
            if any(term in text for term in ("가족", "아이", "부모님", "애기")):
                updated.who.append("FAMILY")
            elif any(term in text for term in couple_terms):
                updated.who.append("COUPLE")
            elif any(term in text for term in ("혼자", "나홀로", "솔로")):
                updated.who.append("SOLO")
            elif any(term in text for term in ("친구", "지인")):
                updated.who.append("FRIENDS")
            else:
                updated.who.append(text)

        elif asking_slot == "vibe":
            if any(term in text for term in ("조용", "고즈넉", "한적", "힐링")):
                updated.vibe.append("QUIET")
            elif any(term in text for term in ("활기", "핫플", "볼거리", "북적")):
                updated.vibe.append("LIVELY")
            elif any(term in text for term in ("자연", "풍경", "경치")):
                updated.vibe.append("NATURE")
            elif any(term in text for term in ("역사", "유래", "전통")):
                updated.vibe.append("HISTORICAL")
            else:
                updated.vibe.append(text)

        elif asking_slot == "when":
            updated.when.append(text)

        return updated
