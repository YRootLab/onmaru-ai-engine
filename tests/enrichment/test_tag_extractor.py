"""Unit tests for offline vibe & companion tag extraction (Issue #131)."""

from __future__ import annotations

from onmaru_ai.enrichment.tags import (
    TAG_VOCABULARY,
    TAG_VOCABULARY_VERSION,
    GroundedTag,
    TagExtractor,
    validate_grounded_tag,
)
from scripts.run_tag_extraction_batch import run_batch_extraction


def test_grounded_tag_extraction_with_valid_offsets() -> None:
    text = (
        "종로구 북촌 한옥마을에 자리한 전통 가옥입니다. "
        "고즈넉하고 조용한 정원에서 차를 마실 수 있습니다. "
        "온 가족과 아이들이 함께 방문하기 좋은 문화 공간입니다."
    )
    extractor = TagExtractor()
    tags = extractor.extract_tags("place-1", text)

    assert len(tags) >= 2
    tag_ids = {t.tag_id for t in tags}
    assert "QUIET" in tag_ids
    assert "FAMILY" in tag_ids

    # Acceptance criterion: Tags are saved with exact evidence offsets
    for tag in tags:
        assert tag.start_offset >= 0
        assert tag.end_offset <= len(text)
        assert tag.start_offset < tag.end_offset
        assert text[tag.start_offset : tag.end_offset] == tag.evidence_text
        assert validate_grounded_tag(tag, text) is True


def test_tag_without_evidence_is_discarded() -> None:
    text = "도심 한복판에 위치한 비즈니스 호텔입니다."
    extractor = TagExtractor()
    tags = extractor.extract_tags("place-2", text)

    # Acceptance criterion: Tags without evidence in text are not extracted/saved
    assert len(tags) == 0

    # Explicitly test that an ungrounded tag fails validation
    fake_tag = GroundedTag(
        tag_id="QUIET",
        label="고즈넉함",
        category="VIBE",
        place_id="place-2",
        start_offset=0,
        end_offset=5,
        evidence_text="도심 한복",  # Does not contain any keywords for QUIET
        vocabulary_version=TAG_VOCABULARY_VERSION,
    )
    assert validate_grounded_tag(fake_tag, text) is False


def test_tag_vocabulary_immutability_and_version() -> None:
    assert len(TAG_VOCABULARY) >= 8
    assert TAG_VOCABULARY_VERSION == "vibe-tags-v1"

    for tag_def in TAG_VOCABULARY:
        assert tag_def.category in ("VIBE", "COMPANION", "CONTEXT")
        assert len(tag_def.keywords) > 0
        assert len(tag_def.label) > 0


def test_batch_extraction_and_precision_report() -> None:
    sample_records = [
        {
            "placeId": "p-101",
            "name": "북촌 한옥 스테이",
            "detail_overview": (
                "고즈넉하고 아늑한 분위기의 한옥 숙소입니다. "
                "연인과 데이트 코스로 인기가 높습니다."
            ),
        },
        {
            "placeId": "p-102",
            "name": "남산골 야경 쉼터",
            "detail_overview": "은은한 달빛과 야경이 아름다운 산책로가 조성되어 있습니다.",
        },
        {
            "placeId": "p-103",
            "name": "평범한 상가 건물",
            "detail_overview": "사무실 전용 빌딩입니다.",
        },
    ]

    extracted_tags, report = run_batch_extraction(sample_records, sample_size=10)

    # Acceptance criterion: Sample precision is reported
    assert report.total_places_processed == 3
    assert report.places_with_tags == 2
    assert report.total_tags_extracted >= 3
    assert report.sample_precision_rate == 100.0
    assert len(report.samples) > 0
    assert all(s.review_status == "APPROVED" for s in report.samples)
