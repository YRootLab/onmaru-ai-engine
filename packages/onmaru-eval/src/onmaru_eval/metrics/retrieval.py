"""Retrieval and generation quality metrics re-exported from onmaru_ai."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def ndcg_at_k(retrieved_refs: Sequence[str], grades: Mapping[str, int], k: int = 3) -> float:
    """Normalized Discounted Cumulative Gain at k."""
    actual_dcg = 0.0
    for i, ref in enumerate(retrieved_refs[:k]):
        grade = grades.get(ref, 0)
        actual_dcg += (2**grade - 1) / math.log2(i + 2)

    ideal_grades = sorted(grades.values(), reverse=True)[:k]
    ideal_dcg = sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(ideal_grades))
    if ideal_dcg == 0.0:
        return 1.0
    return float(round(actual_dcg / ideal_dcg, 6))


def recall_at_k(retrieved_refs: Sequence[str], relevant_refs: Sequence[str], k: int = 5) -> float:
    """Recall at k."""
    if not relevant_refs:
        return 1.0
    top_k = set(retrieved_refs[:k])
    found = sum(ref in top_k for ref in relevant_refs)
    return float(round(found / len(relevant_refs), 6))
