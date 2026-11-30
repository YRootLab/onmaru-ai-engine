"""Retrieval evaluation runner measuring Recall@10 and nDCG@10 (Issue #122)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.planner import QueryPlanner
from onmaru_eval.metrics.retrieval import ndcg_at_k, recall_at_k
from onmaru_eval.models import (
    CaseExecutionResult,
    EvaluationCase,
    OutcomeType,
    RunnerSummary,
)
from onmaru_eval.runners.base import BaseRunner

logger = logging.getLogger(__name__)

TIER_GRADES: dict[str, int] = {
    "TIER_1": 3,
    "TIER_2": 2,
    "TIER_3": 1,
}


class RetrievalRunner(BaseRunner):
    """Evaluates search retrieval ranking against expected place ground truths."""

    def __init__(self, catalog: tuple[CatalogEntry, ...] = ()) -> None:
        self._catalog = catalog
        self._planner = QueryPlanner(catalog=catalog)

    @property
    def name(self) -> str:
        return "retrieval"

    def run_case(self, case: EvaluationCase) -> CaseExecutionResult:
        if not case.is_answerable:
            return CaseExecutionResult(
                caseId=case.id,
                passed=True,
                isAnswerable=False,
                outcome="NECESSARY_CLARIFICATION",
                observed={"status": "SKIPPED_UNANSWERABLE"},
            )

        expected_places = case.expected.expected_places
        if not expected_places:
            # If no expected places ground truth, pass as unconstrained
            return CaseExecutionResult(
                caseId=case.id,
                passed=True,
                isAnswerable=True,
                outcome="ANSWERED",
                observed={"status": "NO_GROUND_TRUTH"},
            )

        # Build grades mapping and relevant refs
        grades: dict[str, int] = {}
        relevant_refs: list[str] = []
        for ep in expected_places:
            pid = ep.get("placeId") or ep.get("place_id")
            if pid:
                tier = ep.get("tier", "TIER_1")
                grade = TIER_GRADES.get(tier, 2)
                grades[pid] = grade
                relevant_refs.append(pid)

        # Retrieve candidate IDs from catalog matching query/context
        retrieved_ids = self._retrieve_candidates(case)

        recall_10 = recall_at_k(retrieved_ids, relevant_refs, k=10)
        ndcg_10 = ndcg_at_k(retrieved_ids, grades, k=10)

        passed = recall_10 >= 0.5 or (
            len(relevant_refs) > 0 and any(r in retrieved_ids[:10] for r in relevant_refs)
        )
        outcome: OutcomeType = "ANSWERED" if passed else "FALSE_REJECTION"

        observed: dict[str, Any] = {
            "retrievedCount": len(retrieved_ids),
            "topRetrieved": retrieved_ids[:10],
            "recallAt10": recall_10,
            "ndcgAt10": ndcg_10,
        }

        error_message = (
            None if passed else f"Recall@10 ({recall_10:.2f}) below threshold for {case.id}"
        )

        return CaseExecutionResult(
            caseId=case.id,
            passed=passed,
            isAnswerable=case.is_answerable,
            outcome=outcome,
            observed=observed,
            errorMessage=error_message,
        )

    def _retrieve_candidates(self, case: EvaluationCase) -> list[str]:
        # Filter places in catalog matching query/context
        places = [e for e in self._catalog if e.kind == "PLACE"]
        query_lower = case.query.lower()
        scored: list[tuple[float, str]] = []
        for p in places:
            score = 0.0
            if p.display_label.lower() in query_lower:
                score += 3.0
            if any(syn.lower() in query_lower for syn in p.synonyms):
                score += 2.0
            if case.context.get("regionCode") and p.region_code == case.context.get("regionCode"):
                score += 1.0
            scored.append((score, p.code))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [pid for _, pid in scored]

    def run_suite(self, cases: Sequence[EvaluationCase]) -> RunnerSummary:
        results = [self.run_case(case) for case in cases]
        passed = sum(1 for r in results if r.passed)
        failed = len(results) - passed
        pass_rate = round(passed / len(results), 4) if results else 1.0
        return RunnerSummary(
            name=self.name,
            totalCases=len(results),
            passedCases=passed,
            failedCases=failed,
            passRate=pass_rate,
            results=tuple(results),
        )
