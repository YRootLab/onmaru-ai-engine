"""Deterministic catalog grounding engine (Issue #124).

Performs exact, synonym, and trigram matching to ground mentions to CatalogEntry codes,
and detects ambiguous multiple candidates.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from onmaru_ai.query.categories import resolve_category_code
from onmaru_ai.query.dictionary import CatalogEntry

MatchType = Literal["EXACT", "SYNONYM", "TRIGRAM"]
GroundingStatus = Literal["RESOLVED", "AMBIGUOUS", "UNRESOLVED"]


@dataclass(frozen=True)
class GroundedMatch:
    entry: CatalogEntry
    score: float
    match_type: MatchType
    matched_term: str


@dataclass(frozen=True)
class GroundingResult:
    status: GroundingStatus
    matches: tuple[GroundedMatch, ...]
    query_term: str

    @property
    def primary_match(self) -> GroundedMatch | None:
        if self.status == "RESOLVED" and self.matches:
            return self.matches[0]
        return None

    @property
    def candidate_codes(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(m.entry.code for m in self.matches))


def char_ngrams(text: str, n: int = 3) -> set[str]:
    """Generate character n-grams from Korean/alphanumeric text."""
    clean = "".join(text.split()).lower()
    if len(clean) < n:
        return {clean} if clean else set()
    return {clean[i:i + n] for i in range(len(clean) - n + 1)}


def trigram_similarity(s1: str, s2: str) -> float:
    """Calculate character trigram Dice similarity coefficient."""
    ngrams1 = char_ngrams(s1, 3)
    ngrams2 = char_ngrams(s2, 3)
    if not ngrams1 and not ngrams2:
        return 1.0 if s1 == s2 else 0.0
    if not ngrams1 or not ngrams2:
        return 0.0
    intersection = len(ngrams1 & ngrams2)
    total = len(ngrams1) + len(ngrams2)
    return round((2.0 * intersection) / total, 4)


class CatalogGrounder:
    """Grounds user terms deterministically against a reviewed catalog snapshot."""

    def __init__(self, catalog: tuple[CatalogEntry, ...]) -> None:
        self._catalog = catalog
        self._active_entries = tuple(e for e in catalog if e.status == "ACTIVE")

    def ground(
        self,
        term: str,
        *,
        kind: Literal["PLACE", "REGION", "CATEGORY"] | None = None,
        preferred_region: str | None = None,
    ) -> GroundingResult:
        """Ground a term against catalog. Returns RESOLVED, AMBIGUOUS, or UNRESOLVED."""
        clean_term = term.strip()
        if not clean_term:
            return GroundingResult(status="UNRESOLVED", matches=(), query_term=term)

        # 0. Check category expression mapping shortcut
        if kind is None or kind == "CATEGORY":
            resolved_cat = resolve_category_code(clean_term)
            if resolved_cat is not None:
                cat_entries = tuple(
                    e for e in self._active_entries
                    if e.kind == "CATEGORY" and e.code == resolved_cat
                )
                if cat_entries:
                    m = GroundedMatch(
                        entry=cat_entries[0],
                        score=1.0,
                        match_type="EXACT",
                        matched_term=clean_term,
                    )
                    return GroundingResult(status="RESOLVED", matches=(m,), query_term=term)

        pool = self._active_entries
        if kind is not None:
            pool = tuple(e for e in pool if e.kind == kind)

        # 1. Exact match on display_label or code
        exact_matches: list[GroundedMatch] = []
        for e in pool:
            if clean_term == e.display_label or clean_term.upper() == e.code.upper():
                exact_matches.append(
                    GroundedMatch(entry=e, score=1.0, match_type="EXACT", matched_term=clean_term)
                )

        if exact_matches:
            return self._resolve_multiple(exact_matches, preferred_region, clean_term)

        # 2. Synonym match
        synonym_matches: list[GroundedMatch] = []
        for e in pool:
            for syn in (*e.synonyms, *e.search_aliases):
                if clean_term == syn:
                    synonym_matches.append(
                        GroundedMatch(
                            entry=e,
                            score=0.95,
                            match_type="SYNONYM",
                            matched_term=syn,
                        )
                    )
                    break

        if synonym_matches:
            return self._resolve_multiple(synonym_matches, preferred_region, clean_term)

        # 3. Trigram similarity match
        trigram_matches: list[GroundedMatch] = []
        best_score = 0.0
        for e in pool:
            targets = (e.display_label, *e.synonyms, *e.search_aliases)
            scores = [trigram_similarity(clean_term, t) for t in targets]
            max_s = max(scores) if scores else 0.0
            if max_s >= 0.6:
                if max_s > best_score:
                    best_score = max_s
                trigram_matches.append(
                    GroundedMatch(
                        entry=e,
                        score=max_s,
                        match_type="TRIGRAM",
                        matched_term=e.display_label,
                    )
                )

        if trigram_matches:
            # Filter matches within 0.05 of the top score
            top_matches = [m for m in trigram_matches if m.score >= best_score - 0.05]
            return self._resolve_multiple(top_matches, preferred_region, clean_term)

        return GroundingResult(status="UNRESOLVED", matches=(), query_term=term)

    def _resolve_multiple(
        self,
        matches: list[GroundedMatch],
        preferred_region: str | None,
        term: str,
    ) -> GroundingResult:
        # Deduplicate matches by entry code
        unique_by_code: dict[str, GroundedMatch] = {}
        for m in matches:
            if m.entry.code not in unique_by_code or m.score > unique_by_code[m.entry.code].score:
                unique_by_code[m.entry.code] = m
        deduped = tuple(unique_by_code.values())

        if len(deduped) == 1:
            return GroundingResult(status="RESOLVED", matches=deduped, query_term=term)

        # If multiple places have the same name in different regions, check preferred_region
        if preferred_region is not None:
            region_filtered = tuple(
                m for m in deduped
                if m.entry.region_code and m.entry.region_code.upper() == preferred_region.upper()
            )
            if len(region_filtered) == 1:
                return GroundingResult(
                    status="RESOLVED",
                    matches=region_filtered,
                    query_term=term,
                )

        # Multiple candidates remain unresolved -> AMBIGUOUS
        return GroundingResult(status="AMBIGUOUS", matches=deduped, query_term=term)
