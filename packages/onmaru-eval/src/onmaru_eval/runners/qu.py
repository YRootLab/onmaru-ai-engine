"""Query Understanding (QU) runner for onmaru-eval."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from onmaru_ai.query import CatalogEntry
from onmaru_ai.query.interpretation import InterpretationError, interpret
from onmaru_eval.models import (
    CaseExecutionResult,
    EvaluationCase,
    OutcomeType,
    RunnerSummary,
)
from onmaru_eval.runners.base import DEFAULT_CATALOG, build_safe_query_request


class QueryUnderstandingRunner:
    """Runner for Query Understanding: interpretation status, slots, and rejections."""

    def __init__(self, catalog: tuple[CatalogEntry, ...] = DEFAULT_CATALOG) -> None:
        self.catalog = catalog

    def run_case(self, case: EvaluationCase) -> CaseExecutionResult:
        res = self._run_case_internal(case)
        if case.tags and not res.tags:
            return res.model_copy(update={"tags": case.tags})
        return res

    def _run_case_internal(self, case: EvaluationCase) -> CaseExecutionResult:
        request = build_safe_query_request(case)
        expected = case.expected

        try:
            interp = interpret(request, self.catalog)
        except InterpretationError as err:
            # Case ended with clarification/rejection error
            observed: dict[str, Any] = {"status": "REJECTED", "reason": err.reason}
            if expected.status in ("REJECTED", "CLARIFY"):
                # Was expected to reject/clarify
                matches_reason = (expected.reason is None) or (expected.reason == err.reason)
                outcome: OutcomeType = (
                    "NECESSARY_CLARIFICATION"
                    if not case.is_answerable
                    else "UNNECESSARY_CLARIFICATION"
                )
                if matches_reason:
                    return CaseExecutionResult(
                        caseId=case.id,
                        passed=True,
                        isAnswerable=case.is_answerable,
                        outcome=outcome,
                        observed=observed,
                    )
                return CaseExecutionResult(
                    caseId=case.id,
                    passed=False,
                    isAnswerable=case.is_answerable,
                    outcome=outcome,
                    observed=observed,
                    errorMessage=f"Reason mismatch: expected {expected.reason}, got {err.reason}",
                )

            # Query was expected to be interpreted, but was rejected!
            rejected_outcome: OutcomeType = (
                "UNNECESSARY_CLARIFICATION" if case.is_answerable else "ERROR"
            )
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome=rejected_outcome,
                observed=observed,
                errorMessage=f"Unexpected rejection with reason {err.reason}",
            )

        # Interpretation succeeded
        observed_success: dict[str, Any] = {
            "status": "INTERPRETED",
            "operation": interp.operation,
            "targets": list(interp.targets),
            "positive": list(interp.positive),
            "negative": list(interp.negative),
            "fields": list(interp.fields),
            "hasBody": interp.has_body,
            "hasNegation": interp.has_negation,
        }

        if expected.status in ("REJECTED", "CLARIFY"):
            # Expected rejection/clarification, but was erroneously accepted!
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome="ANSWERED",
                observed=observed_success,
                errorMessage=f"Expected rejection with {expected.reason}, but was interpreted",
            )

        # Validate extracted slots
        errors: list[str] = []
        if expected.operation is not None and interp.operation != expected.operation:
            errors.append(
                f"operation mismatch: expected {expected.operation}, got {interp.operation}"
            )
        if expected.targets and list(interp.targets) != list(expected.targets):
            errors.append(f"targets mismatch: expected {expected.targets}, got {interp.targets}")
        if expected.positive and set(interp.positive) != set(expected.positive):
            errors.append(
                f"positive concepts mismatch: expected {expected.positive}, got {interp.positive}"
            )
        if expected.negative and set(interp.negative) != set(expected.negative):
            errors.append(
                f"negative concepts mismatch: expected {expected.negative}, got {interp.negative}"
            )
        if expected.fields and list(interp.fields) != list(expected.fields):
            errors.append(f"fields mismatch: expected {expected.fields}, got {interp.fields}")

        observed_success["expectationsChecked"] = True
        if errors:
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome="EXPECTATION_MISMATCH",
                observed=observed_success,
                errorMessage="; ".join(errors),
            )

        return CaseExecutionResult(
            caseId=case.id,
            passed=True,
            isAnswerable=case.is_answerable,
            outcome="ANSWERED",
            observed=observed_success,
        )

    def run_suite(self, cases: Sequence[EvaluationCase]) -> RunnerSummary:
        results = [self.run_case(case) for case in cases]
        passed = sum(1 for r in results if r.passed)
        total = len(results)
        failed = total - passed
        pass_rate = round(passed / total, 4) if total > 0 else 1.0

        return RunnerSummary(
            name="qu",
            totalCases=total,
            passedCases=passed,
            failedCases=failed,
            passRate=pass_rate,
            results=tuple(results),
        )
