"""Unit tests for flexibility and retrieval metrics."""

from onmaru_eval.metrics.flexibility import compute_flexibility_metrics
from onmaru_eval.metrics.retrieval import ndcg_at_k, recall_at_k
from onmaru_eval.models import CaseExecutionResult


def test_compute_flexibility_metrics_all_success() -> None:
    results = [
        CaseExecutionResult(
            caseId="c1",
            passed=True,
            isAnswerable=True,
            outcome="ANSWERED",
        ),
        CaseExecutionResult(
            caseId="c2",
            passed=True,
            isAnswerable=True,
            outcome="ANSWERED",
        ),
        CaseExecutionResult(
            caseId="c3",
            passed=True,
            isAnswerable=False,
            outcome="NECESSARY_CLARIFICATION",
        ),
    ]

    metrics = compute_flexibility_metrics(results)

    # Answerable Query Rate: 2/2 = 1.0
    assert metrics.answerable_query_rate.numerator == 2
    assert metrics.answerable_query_rate.denominator == 2
    assert metrics.answerable_query_rate.value == 1.0
    assert metrics.answerable_query_rate.failed_case_ids == ()

    # False Rejection Rate: 0/2 = 0.0
    assert metrics.false_rejection_rate.numerator == 0
    assert metrics.false_rejection_rate.denominator == 2
    assert metrics.false_rejection_rate.value == 0.0
    assert metrics.false_rejection_rate.failed_case_ids == ()

    # Clarification Rate:
    # overall: 1/3
    assert metrics.clarification_rate.overall.numerator == 1
    assert metrics.clarification_rate.overall.denominator == 3
    # necessary: 1/1 = 1.0
    assert metrics.clarification_rate.necessary.numerator == 1
    assert metrics.clarification_rate.necessary.denominator == 1
    assert metrics.clarification_rate.necessary.value == 1.0
    # unnecessary: 0/2 = 0.0
    assert metrics.clarification_rate.unnecessary.numerator == 0
    assert metrics.clarification_rate.unnecessary.denominator == 2
    assert metrics.clarification_rate.unnecessary.value == 0.0


def test_compute_flexibility_metrics_with_rejections_and_unnecessary_clarifications() -> None:
    results = [
        CaseExecutionResult(
            caseId="c1",
            passed=True,
            isAnswerable=True,
            outcome="ANSWERED",
        ),
        CaseExecutionResult(
            caseId="c2",
            passed=False,
            isAnswerable=True,
            outcome="UNNECESSARY_CLARIFICATION",
            errorMessage="Should have been answered",
        ),
        CaseExecutionResult(
            caseId="c3",
            passed=False,
            isAnswerable=True,
            outcome="FALSE_REJECTION",
            errorMessage="Dropped meaning",
        ),
        CaseExecutionResult(
            caseId="c4",
            passed=False,
            isAnswerable=False,
            outcome="ERROR",
            errorMessage="Failed to clarify",
        ),
    ]

    metrics = compute_flexibility_metrics(results)

    # 1 passed out of 3 answerable
    assert metrics.answerable_query_rate.numerator == 1
    assert metrics.answerable_query_rate.denominator == 3
    assert metrics.answerable_query_rate.failed_case_ids == ("c2", "c3")

    # 2 false rejections out of 3 answerable
    assert metrics.false_rejection_rate.numerator == 2
    assert metrics.false_rejection_rate.denominator == 3
    assert metrics.false_rejection_rate.failed_case_ids == ("c2", "c3")

    # 1 unnecessary clarification out of 3 answerable
    assert metrics.clarification_rate.unnecessary.numerator == 1
    assert metrics.clarification_rate.unnecessary.denominator == 3
    assert metrics.clarification_rate.unnecessary.failed_case_ids == ("c2",)

    # 0 necessary clarification out of 1 unanswerable
    assert metrics.clarification_rate.necessary.numerator == 0
    assert metrics.clarification_rate.necessary.denominator == 1
    assert metrics.clarification_rate.necessary.failed_case_ids == ("c4",)


def test_retrieval_metrics() -> None:
    assert recall_at_k(["r1", "r2", "r3"], ["r1", "r4"]) == 0.5
    assert recall_at_k([], ["r1"]) == 0.0
    assert recall_at_k(["r1"], []) == 1.0

    grades = {"r1": 2, "r2": 1, "r3": 0}
    assert ndcg_at_k(["r1", "r2"], grades, k=2) == 1.0
    assert ndcg_at_k(["r3", "r1"], grades, k=2) < 1.0
