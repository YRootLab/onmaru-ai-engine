"""Base runner definitions and helper factories for onmaru-eval."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any

from onmaru_ai.contracts import SafeQueryRequest
from onmaru_ai.query import CatalogEntry
from onmaru_eval.models import CaseExecutionResult, EvaluationCase, RunnerSummary


class BaseRunner(ABC):
    """Abstract base runner for onmaru-eval."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def run_case(self, case: EvaluationCase) -> CaseExecutionResult: ...

    @abstractmethod
    def run_suite(self, cases: Sequence[EvaluationCase]) -> RunnerSummary: ...


DEFAULT_CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(code="JEONJU", kind="REGION", display_label="전주", synonyms=("전주시",)),
    CatalogEntry(code="SEOUL", kind="REGION", display_label="서울", synonyms=("서울시",)),
    CatalogEntry(code="BUSAN", kind="REGION", display_label="부산"),
    CatalogEntry(code="GYEONGGI", kind="REGION", display_label="경기"),
    CatalogEntry(code="p1", kind="PLACE", display_label="경복궁", region_code="SEOUL"),
    CatalogEntry(code="p2", kind="PLACE", display_label="덕수궁", region_code="SEOUL"),
    CatalogEntry(
        code="p3",
        kind="PLACE",
        display_label="전주한옥마을",
        region_code="JEONJU",
        synonyms=("전주 한옥마을",),
    ),
    CatalogEntry(code="p4", kind="PLACE", display_label="중앙시장", region_code="SEOUL"),
    CatalogEntry(code="p5", kind="PLACE", display_label="중앙시장", region_code="BUSAN"),
)


def build_safe_query_request(case: EvaluationCase) -> SafeQueryRequest:
    """Build SafeQueryRequest from an EvaluationCase."""
    context: dict[str, Any] = {
        "regionCode": None,
        "pinnedPlaceIds": [],
        "excludedPlaceIds": [],
        "lastConfirmedPlaceIds": [],
        **case.context,
    }
    authority_bounds: dict[str, Any] = {
        "filters": {
            "filterHash": "sha256:" + "a" * 64,
            "publicOnly": True,
            "placeIds": None,
            "regionCodes": None,
            "categoryCodes": None,
            "pinnedPlaceIds": [],
            "excludedPlaceIds": [],
            **case.authority_bounds.get("filters", {}),
        },
        "allowedCanonicalFields": case.authority_bounds.get(
            "allowedCanonicalFields",
            ["PUBLIC_ADDRESS", "REGION_CODE", "CATEGORY_CODE", "PUBLIC_STATUS"],
        ),
    }
    return SafeQueryRequest.model_validate(
        {
            "schemaVersion": "ai-safe-query.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "safeQuery": case.query,
            "confirmedContext": context,
            "authorityBounds": authority_bounds,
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
        }
    )
