"""Category catalog entries and Korean user expression mappings (Issue #124)."""
from __future__ import annotations

from typing import Final

from onmaru_ai.corpus.categories import APPROVED_CANONICAL_CATEGORIES
from onmaru_ai.query.dictionary import CatalogEntry

# User expression to category code mapping table
CATEGORY_EXPRESSION_MAPPINGS: Final[dict[str, str]] = {
    # HISTORIC_SITE (궁궐, 고궁, 사적지, 유적지)
    "궁궐": "HISTORIC_SITE",
    "고궁": "HISTORIC_SITE",
    "궁": "HISTORIC_SITE",
    "유적지": "HISTORIC_SITE",
    "사적지": "HISTORIC_SITE",
    "역사유적": "HISTORIC_SITE",
    "성곽": "HISTORIC_SITE",
    "읍성": "HISTORIC_SITE",
    # HANOK_CAFE (찻집, 전통찻집, 다원)
    "찻집": "HANOK_CAFE",
    "전통찻집": "HANOK_CAFE",
    "다원": "HANOK_CAFE",
    "한옥카페": "HANOK_CAFE",
    "티하우스": "HANOK_CAFE",
    # HANOK_STAY (한옥스테이, 고택스테이, 한옥숙소)
    "한옥스테이": "HANOK_STAY",
    "고택스테이": "HANOK_STAY",
    "한옥숙소": "HANOK_STAY",
    "한옥민박": "HANOK_STAY",
    "한옥호텔": "HANOK_STAY",
    "한옥펜션": "HANOK_STAY",
    # TRADITIONAL_MARKET (전통시장, 재래시장, 오일장)
    "전통시장": "TRADITIONAL_MARKET",
    "재래시장": "TRADITIONAL_MARKET",
    "오일장": "TRADITIONAL_MARKET",
    "야시장": "TRADITIONAL_MARKET",
    # HANOK_EXPERIENCE (한옥체험, 전통체험)
    "한옥체험": "HANOK_EXPERIENCE",
    "전통체험": "HANOK_EXPERIENCE",
    "다도체험": "HANOK_EXPERIENCE",
    "공예체험": "HANOK_EXPERIENCE",
    "한복체험": "HANOK_EXPERIENCE",
    # CULTURE_ART (문화예술, 박물관, 미술관)
    "박물관": "CULTURE_ART",
    "미술관": "CULTURE_ART",
    "전시관": "CULTURE_ART",
    "기념관": "CULTURE_ART",
    "문화예술": "CULTURE_ART",
    # TRADITIONAL_FOOD (전통음식, 향토음식)
    "전통음식": "TRADITIONAL_FOOD",
    "향토음식": "TRADITIONAL_FOOD",
    "전통맛집": "TRADITIONAL_FOOD",
    "한정식": "TRADITIONAL_FOOD",
    # GARDEN_ECOLOGY (정원, 생태공원, 수목원)
    "정원": "GARDEN_ECOLOGY",
    "생태공원": "GARDEN_ECOLOGY",
    "수목원": "GARDEN_ECOLOGY",
    "식물원": "GARDEN_ECOLOGY",
    # LOCAL_SCENE (마을, 골목길, 벽화마을)
    "벽화마을": "LOCAL_SCENE",
    "골목길": "LOCAL_SCENE",
    "예술마을": "LOCAL_SCENE",
    # NATURE_SITE (자연명소, 계곡, 폭포)
    "자연명소": "NATURE_SITE",
    "계곡": "NATURE_SITE",
    "폭포": "NATURE_SITE",
    # LEISURE_ACTIVITY (레저, 트레킹, 걷기길)
    "트레킹": "LEISURE_ACTIVITY",
    "둘레길": "LEISURE_ACTIVITY",
    "산책로": "LEISURE_ACTIVITY",
    # HANOK (한옥, 고택 전반)
    "한옥": "HANOK",
    "고택": "HANOK",
    "종택": "HANOK",
}

DEFAULT_CATEGORY_ENTRIES: Final[tuple[CatalogEntry, ...]] = (
    CatalogEntry(
        code="HISTORIC_SITE",
        kind="CATEGORY",
        display_label="유적지·고궁",
        synonyms=("궁궐", "고궁", "궁", "유적지", "사적지", "역사유적", "성곽", "읍성"),
    ),
    CatalogEntry(
        code="HANOK_CAFE",
        kind="CATEGORY",
        display_label="한옥카페·찻집",
        synonyms=("찻집", "전통찻집", "다원", "한옥카페", "한옥 카페", "티하우스"),
    ),
    CatalogEntry(
        code="HANOK_STAY",
        kind="CATEGORY",
        display_label="한옥스테이",
        synonyms=("한옥스테이", "한옥 스테이", "고택스테이", "한옥숙소", "한옥 숙소",
                  "한옥민박", "한옥호텔", "한옥펜션"),
    ),
    CatalogEntry(
        code="TRADITIONAL_MARKET",
        kind="CATEGORY",
        display_label="전통시장",
        synonyms=("전통시장", "재래시장", "시장", "오일장", "야시장"),
    ),
    CatalogEntry(
        code="HANOK_EXPERIENCE",
        kind="CATEGORY",
        display_label="한옥체험",
        synonyms=("한옥체험", "한옥 체험", "전통체험", "다도체험", "공예체험", "한복체험"),
    ),
    CatalogEntry(
        code="CULTURE_ART",
        kind="CATEGORY",
        display_label="문화예술시설",
        synonyms=("문화시설", "박물관", "미술관", "전시관", "기념관", "문화예술"),
    ),
    CatalogEntry(
        code="TRADITIONAL_FOOD",
        kind="CATEGORY",
        display_label="전통음식점",
        synonyms=("전통음식", "향토음식", "전통맛집", "한정식"),
    ),
    CatalogEntry(
        code="GARDEN_ECOLOGY",
        kind="CATEGORY",
        display_label="정원·생태",
        synonyms=("정원", "생태공원", "수목원", "식물원"),
    ),
    CatalogEntry(
        code="LOCAL_SCENE",
        kind="CATEGORY",
        display_label="골목·마을명소",
        synonyms=("벽화마을", "골목길", "예술마을"),
    ),
    CatalogEntry(
        code="NATURE_SITE",
        kind="CATEGORY",
        display_label="자연명소",
        synonyms=("자연명소", "계곡", "폭포"),
    ),
    CatalogEntry(
        code="LEISURE_ACTIVITY",
        kind="CATEGORY",
        display_label="레저·활동",
        synonyms=("레저", "트레킹", "둘레길", "산책로"),
    ),
    CatalogEntry(
        code="HANOK",
        kind="CATEGORY",
        display_label="한옥",
        synonyms=("한옥", "고택", "종택"),
    ),
)


def resolve_category_code(expression: str) -> str | None:
    """Resolve user expression to canonical category code."""
    expr = expression.strip()
    if expr in CATEGORY_EXPRESSION_MAPPINGS:
        return CATEGORY_EXPRESSION_MAPPINGS[expr]
    upper = expr.upper()
    if upper in APPROVED_CANONICAL_CATEGORIES:
        return upper
    return None
