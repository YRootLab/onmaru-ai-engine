"""Versioned stage measurements; never substitute these for legacy gates."""

from collections.abc import Callable, Sequence

from onmaru_eval.models import CaseExecutionResult, MetricWithCases, StageObservations


def observe_stages(results: Sequence[CaseExecutionResult]) -> StageObservations:
    def measure(
        population: Sequence[CaseExecutionResult], predicate: Callable[[CaseExecutionResult], bool],
        *, accuracy: bool = False,
    ) -> MetricWithCases | None:
        if not population:
            return None
        selected = [r for r in population if predicate(r)]
        failures = [r for r in population if not predicate(r)] if accuracy else selected
        return MetricWithCases(
            numerator=len(selected), denominator=len(population),
            value=round(len(selected) / len(population), 6),
            failedCaseIds=tuple(r.case_id for r in failures),
        )

    answerable = [r for r in results if r.is_answerable]
    checked = [r for r in results if r.observed.get("expectationsChecked") is True]
    planned = [r for r in answerable if "route" in r.observed]
    generated = [r for r in answerable if "grounded" in r.observed]
    return StageObservations(
        explicitRejectionRate=measure(answerable, lambda r: r.outcome in (
            "FALSE_REJECTION", "UNNECESSARY_CLARIFICATION",
        )),
        executionErrorRate=measure(results, lambda r: r.outcome == "ERROR"),
        expectationAccuracy=measure(checked, lambda r: r.passed, accuracy=True),
        searchPlanEntryRate=measure(planned, lambda r: r.observed["route"] in (
            "SQL_ONLY", "LEXICAL_ONLY", "DENSE_ONLY", "HYBRID", "SQL_PLUS_RETRIEVAL",
        ), accuracy=True),
        groundedAnswerRate=measure(generated, lambda r: r.observed["grounded"] is True,
                                  accuracy=True),
    )
