"""Candidate probe search for sufficiency evaluation (Issue #127).

Calculates candidate counts, region distribution, category distribution,
and normalized entropy across candidate pools without triggering full generation.
"""
from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from onmaru_ai.contracts.models import SafeQueryRequest

if TYPE_CHECKING:
    from onmaru_ai.query.dictionary import CatalogEntry


def compute_normalized_entropy(counts: dict[str, int]) -> float:
    """Calculate normalized Shannon entropy in [0.0, 1.0].

    Returns 0.0 when all items fall into a single category or when empty.
    """
    total = sum(counts.values())
    k = len([v for v in counts.values() if v > 0])
    if total <= 0 or k <= 1:
        return 0.0

    entropy = 0.0
    for count in counts.values():
        if count > 0:
            p = count / total
            entropy -= p * math.log2(p)

    max_entropy = math.log2(k)
    if max_entropy <= 0.0:
        return 0.0
    return round(min(1.0, max(0.0, entropy / max_entropy)), 4)


@dataclass(frozen=True, slots=True)
class ProbeDistribution:
    slot: str
    counts: dict[str, int]
    normalized_entropy: float
    top_values: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProbeResult:
    total_candidates: int
    region_counts: dict[str, int]
    category_counts: dict[str, int]
    region_entropy: float
    category_entropy: float
    top_regions: tuple[str, ...]
    top_categories: tuple[str, ...]
    candidate_place_ids: tuple[str, ...]


class CandidateProbe:
    """Exploratory candidate probe without LLM generation."""

    def __init__(self, catalog: Sequence[CatalogEntry] = ()) -> None:
        self._catalog = tuple(catalog)

    def probe(
        self,
        request: SafeQueryRequest | None = None,
        *,
        where_terms: Sequence[str] = (),
        what_terms: Sequence[str] = (),
        candidates: Sequence[dict[str, Any]] | None = None,
    ) -> ProbeResult:
        """Analyze candidate pool distribution for region and category slots."""
        if candidates is not None:
            place_records = list(candidates)
        else:
            # Query active places from catalog
            places = [
                e
                for e in self._catalog
                if getattr(e, "kind", None) == "PLACE" and getattr(e, "status", None) == "ACTIVE"
            ]
            if not places:
                # Fallback: all active entries with region/category codes
                places = [e for e in self._catalog if getattr(e, "status", None) == "ACTIVE"]

            place_records = []
            excluded: set[str] = set()
            allowed_places: set[str] | None = None
            allowed_regions: set[str] | None = None
            allowed_categories: set[str] | None = None

            if request is not None:
                bounds = request.authority_bounds.filters
                excluded = set(bounds.excluded_place_ids)
                if bounds.place_ids is not None:
                    allowed_places = set(bounds.place_ids)
                if bounds.region_codes is not None:
                    allowed_regions = {r.casefold() for r in bounds.region_codes}
                if bounds.category_codes is not None:
                    allowed_categories = {c.casefold() for c in bounds.category_codes}

            where_set = {w.casefold() for w in where_terms} if where_terms else None
            what_set = {w.casefold() for w in what_terms} if what_terms else None

            for p in places:
                place_id = getattr(p, "code", "")
                if place_id in excluded:
                    continue
                if allowed_places is not None and place_id not in allowed_places:
                    continue

                reg = getattr(p, "region_code", None) or ""
                cat = getattr(p, "category_code", None) or ""

                if allowed_regions is not None and reg.casefold() not in allowed_regions:
                    continue
                if allowed_categories is not None and cat.casefold() not in allowed_categories:
                    continue

                if where_set is not None and reg.casefold() not in where_set:
                    continue
                if what_set is not None and cat.casefold() not in what_set:
                    continue

                place_records.append({
                    "place_id": place_id,
                    "region_code": reg,
                    "category_code": cat,
                })

        region_counts = dict(
            Counter(
                str(r["region_code"])
                for r in place_records
                if r.get("region_code")
            )
        )
        category_counts = dict(
            Counter(
                str(r["category_code"])
                for r in place_records
                if r.get("category_code")
            )
        )

        reg_entropy = compute_normalized_entropy(region_counts)
        cat_entropy = compute_normalized_entropy(category_counts)

        top_regions = tuple(
            k for k, _ in sorted(region_counts.items(), key=lambda item: (-item[1], item[0]))[:4]
        )
        top_categories = tuple(
            k for k, _ in sorted(category_counts.items(), key=lambda item: (-item[1], item[0]))[:4]
        )
        candidate_ids = tuple(str(r["place_id"]) for r in place_records if r.get("place_id"))

        return ProbeResult(
            total_candidates=len(place_records),
            region_counts=region_counts,
            category_counts=category_counts,
            region_entropy=reg_entropy,
            category_entropy=cat_entropy,
            top_regions=top_regions,
            top_categories=top_categories,
            candidate_place_ids=candidate_ids,
        )
