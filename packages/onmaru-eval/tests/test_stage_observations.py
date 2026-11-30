"""Legacy gates stay stable while explicit outcomes are observed separately."""

from onmaru_eval.metrics.flexibility import compute_flexibility_metrics
from onmaru_eval.models import CaseExecutionResult


def test_cross_stage_outcomes_preserve_legacy_and_separate_measurements() -> None:
    cases = [
        CaseExecutionResult(caseId="slot", passed=False, isAnswerable=True,
            outcome="EXPECTATION_MISMATCH", observed={"route": "HYBRID",
                "expectationsChecked": True}),
        CaseExecutionResult(caseId="exception", passed=False, isAnswerable=True, outcome="ERROR"),
        CaseExecutionResult(caseId="clarify", passed=False, isAnswerable=True,
            outcome="UNNECESSARY_CLARIFICATION", observed={"route": "CLARIFY_OR_SCOPE"}),
        CaseExecutionResult(caseId="reject", passed=False, isAnswerable=True,
            outcome="FALSE_REJECTION"),
        CaseExecutionResult(caseId="answer", passed=True, isAnswerable=True,
            outcome="ANSWERED", observed={"grounded": True}),
        CaseExecutionResult(caseId="plan", passed=True, isAnswerable=True,
            outcome="ANSWERED", observed={"route": "DENSE_ONLY", "expectationsChecked": True}),
    ]
    metrics = compute_flexibility_metrics(cases)
    assert metrics.answerable_query_rate.numerator == 2
    assert metrics.false_rejection_rate.numerator == 4
    assert metrics.false_rejection_rate.denominator == 6
    stages = metrics.stage_observations
    assert stages is not None
    assert stages.explicit_rejection_rate is not None
    assert stages.execution_error_rate is not None
    assert stages.explicit_rejection_rate.numerator == 2
    assert stages.explicit_rejection_rate.denominator == 6
    assert stages.execution_error_rate.numerator == 1
    assert stages.expectation_accuracy is not None
    assert stages.expectation_accuracy.numerator == 1
    assert stages.expectation_accuracy.denominator == 2
    assert stages.search_plan_entry_rate is not None
    assert stages.search_plan_entry_rate.numerator == 2
    assert stages.search_plan_entry_rate.denominator == 3
    assert stages.grounded_answer_rate is not None
    assert stages.grounded_answer_rate.denominator == 1


def test_unobserved_stages_are_not_measured() -> None:
    metrics = compute_flexibility_metrics([
        CaseExecutionResult(caseId="error", passed=False, isAnswerable=True, outcome="ERROR"),
    ])
    stages = metrics.stage_observations
    assert stages is not None
    assert stages.search_plan_entry_rate is None
    assert stages.expectation_accuracy is None
    assert stages.grounded_answer_rate is None


def test_same_a2_corpus_preserves_legacy_gates() -> None:
    from onmaru_eval.runners.plan import QueryPlannerRunner
    from onmaru_eval.suites import load_suite_cases

    summary = QueryPlannerRunner().run_suite(load_suite_cases("a2"))
    metrics = compute_flexibility_metrics(summary.results)
    assert (metrics.answerable_query_rate.numerator,
            metrics.answerable_query_rate.denominator) == (0, 130)
    assert (metrics.false_rejection_rate.numerator,
            metrics.false_rejection_rate.denominator) == (128, 130)
    stages = metrics.stage_observations
    assert stages is not None
    assert stages.explicit_rejection_rate is not None
    assert (stages.explicit_rejection_rate.numerator,
            stages.explicit_rejection_rate.denominator) == (21, 130)
    assert stages.execution_error_rate is not None
    assert stages.execution_error_rate.numerator == 0
    assert stages.expectation_accuracy is not None
    assert stages.expectation_accuracy.denominator == 107
    assert stages.search_plan_entry_rate is not None
    assert (stages.search_plan_entry_rate.numerator,
            stages.search_plan_entry_rate.denominator) == (109, 130)
    assert stages.grounded_answer_rate is None
