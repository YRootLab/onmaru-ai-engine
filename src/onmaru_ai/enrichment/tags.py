"""Offline vibe and companion tag extraction with mandatory evidence offsets (Issue #131)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

TAG_VOCABULARY_VERSION: Final[str] = "vibe-tags-v1"


@dataclass(frozen=True, slots=True)
class TagDefinition:
    tag_id: str
    label: str
    category: Literal["VIBE", "COMPANION", "CONTEXT"]
    keywords: tuple[str, ...]
    description: str


TAG_VOCABULARY: Final[tuple[TagDefinition, ...]] = (
    # VIBE
    TagDefinition(
        tag_id="QUIET",
        label="고즈넉함",
        category="VIBE",
        keywords=("고즈넉", "한적", "조용", "고요", "정적", "호젓"),
        description="인적이 드물고 차분하게 휴식할 수 있는 고즈넉하고 조용한 분위기",
    ),
    TagDefinition(
        tag_id="COZY",
        label="아늑함",
        category="VIBE",
        keywords=("아늑", "따뜻", "포근", "안락", "편안"),
        description="온기 있고 아늑하며 편안한 감성의 분위기",
    ),
    TagDefinition(
        tag_id="LIVELY",
        label="활기",
        category="VIBE",
        keywords=("활기", "북적", "생기", "시장", "축제", "시끌"),
        description="사람들의 생기와 즐길 거리가 가득한 활기찬 분위기",
    ),
    TagDefinition(
        tag_id="NIGHT_VIEW",
        label="야경",
        category="VIBE",
        keywords=("야경", "밤경치", "달빛", "야간", "노을", "조명"),
        description="은은한 조명이나 아름다운 밤경치를 감상할 수 있는 장소",
    ),
    TagDefinition(
        tag_id="NATURE",
        label="자연",
        category="VIBE",
        keywords=("자연", "숲", "계곡", "산새", "나무", "힐링", "연못"),
        description="자연 경관 및 녹음과 어우러져 편안한 힐링을 주는 장소",
    ),
    # COMPANION
    TagDefinition(
        tag_id="FAMILY",
        label="가족 동반",
        category="COMPANION",
        keywords=("가족", "어린이", "아이", "부모님", "유모차", "가족과"),
        description="아이들이나 어르신을 동반한 온 가족이 방문하기 좋은 장소",
    ),
    TagDefinition(
        tag_id="SOLO",
        label="혼자",
        category="COMPANION",
        keywords=("혼자", "사색", "나홀로", "독서", "혼자서"),
        description="혼자만의 시간과 사색을 즐기기에 적합한 장소",
    ),
    TagDefinition(
        tag_id="DATE",
        label="연인/데이트",
        category="COMPANION",
        keywords=("연인", "데이트", "커플", "로맨틱"),
        description="연인과 함께 특별한 추억을 만들기에 좋은 데이트 코스",
    ),
    # CONTEXT
    TagDefinition(
        tag_id="RAINY_DAY",
        label="비 오는 날",
        category="CONTEXT",
        keywords=("비 오는", "비올 때", "우천", "실내", "빗소리"),
        description="비 오는 날 운치 있게 즐기기 좋거나 실내 활동이 가능한 장소",
    ),
    TagDefinition(
        tag_id="WALKABLE",
        label="산책",
        category="CONTEXT",
        keywords=("산책", "걷기", "둘레길", "마당", "정원", "골목", "돌담길"),
        description="주변 돌담길, 정원, 마당 등을 여유롭게 걷기 좋은 장소",
    ),
)

TAG_BY_ID: Final[dict[str, TagDefinition]] = {tag.tag_id: tag for tag in TAG_VOCABULARY}
_SENTENCE_BOUNDARY = re.compile(r"[^.!?\n\r]+(?:[.!?\n\r]+|$)")


class GroundedTag(BaseModel):
    """A grounded tag backed by an exact substring evidence span in source text."""

    model_config = ConfigDict(extra="forbid")

    tag_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    category: str = Field(min_length=1)
    place_id: str = Field(min_length=1)
    chunk_id: str | None = None
    start_offset: int = Field(ge=0)
    end_offset: int = Field(ge=1)
    evidence_text: str = Field(min_length=1)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    vocabulary_version: str = Field(default=TAG_VOCABULARY_VERSION)


def validate_grounded_tag(tag: GroundedTag, source_text: str) -> bool:
    """Validate that tag offsets strictly match source text and evidence text contains keywords."""
    if not source_text:
        return False
    if tag.start_offset < 0 or tag.end_offset > len(source_text):
        return False
    if tag.start_offset >= tag.end_offset:
        return False

    actual_span = source_text[tag.start_offset:tag.end_offset]
    if actual_span != tag.evidence_text:
        return False

    tag_def = TAG_BY_ID.get(tag.tag_id)
    if tag_def is None:
        return False

    # Evidence must contain at least one recognized keyword for this tag
    return any(kw in tag.evidence_text for kw in tag_def.keywords)


class TagExtractor:
    """Offline batch extractor for grounded vibe and companion tags."""

    def __init__(self, vocabulary: tuple[TagDefinition, ...] = TAG_VOCABULARY) -> None:
        self._vocabulary = vocabulary

    def extract_tags(
        self,
        place_id: str,
        text: str,
        chunk_id: str | None = None,
    ) -> list[GroundedTag]:
        """Extract grounded tags from place text. Discards tags without valid evidence spans."""
        if not text or not text.strip():
            return []

        clean_text = text
        grounded_tags: list[GroundedTag] = []
        seen_tags: set[str] = set()

        for match in _SENTENCE_BOUNDARY.finditer(clean_text):
            sent = match.group().strip()
            if not sent:
                continue
            # Calculate exact character offsets of stripped sentence
            raw = match.group()
            leading_ws = len(raw) - len(raw.lstrip())
            s_start = match.start() + leading_ws
            s_end = s_start + len(sent)

            for tag_def in self._vocabulary:
                if tag_def.tag_id in seen_tags:
                    continue
                if any(kw in sent for kw in tag_def.keywords):
                    tag = GroundedTag(
                        tag_id=tag_def.tag_id,
                        label=tag_def.label,
                        category=tag_def.category,
                        place_id=place_id,
                        chunk_id=chunk_id,
                        start_offset=s_start,
                        end_offset=s_end,
                        evidence_text=clean_text[s_start:s_end],
                        confidence=1.0,
                        vocabulary_version=TAG_VOCABULARY_VERSION,
                    )
                    if validate_grounded_tag(tag, clean_text):
                        grounded_tags.append(tag)
                        seen_tags.add(tag_def.tag_id)

        return grounded_tags
