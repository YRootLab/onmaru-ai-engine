"""Unit tests for threshold gates and regression rules."""

from onmaru_eval.gates.evaluator import evaluate_gates, load_thresholds
from onmaru_eval.models import (
    ClarificationBreakdown,
    FlexibilityMetrics,
    MetricWithCases,
)


def _make_metrics(
    aqr: float = 1.0,
    frr: float = 0.0,
    cr_nec: float = 1.0,
    cr_unnec: float = 0.0,
) -> FlexibilityMetrics:
    return FlexibilityMetrics(
        answerableQueryRate=MetricWithCases(
            numerator=int(aqr * 100),
            denominator=100,
            value=aqr,
            failedCaseIds=(),
        ),
        falseRejectionRate=MetricWithCases(
            numerator=int(frr * 100),
            denominator=100,
            value=frr,
            failedCaseIds=(),
        ),
        clarificationRate=ClarificationBreakdown(
            overall=MetricWithCases(
                numerator=10,
                denominator=100,
                value=0.1,
                failedCaseIds=(),
            ),
            necessary=MetricWithCases(
                numerator=int(cr_nec * 10),
                denominator=10,
                value=cr_nec,
                failedCaseIds=(),
            ),
            unnecessary=MetricWithCases(
                numerator=int(cr_unnec * 100),
                denominator=100,
                value=cr_unnec,
                failedCaseIds=(),
            ),
        ),
    )


def test_load_thresholds() -> None:
    config = load_thresholds()
    assert "suites" in config
    assert "pr" in config["suites"]
    assert "answerableQueryRate" in config["suites"]["pr"]


def test_evaluate_gates_passing() -> None:
    metrics = _make_metrics(aqr=0.98, frr=0.02, cr_nec=1.0, cr_unnec=0.01)
    result = evaluate_gates(suite="pr", metrics=metrics)
    assert result.passed is True
    assert result.violations == ()


def test_evaluate_gates_failing_absolute_threshold() -> None:
    # AQR drops below 0.95
    metrics = _make_metrics(aqr=0.90, frr=0.10)
    result = evaluate_gates(suite="pr", metrics=metrics)
    assert result.passed is False
    assert any(v.metric == "answerableQueryRate" for v in result.violations)
    assert any(v.metric == "falseRejectionRate" for v in result.violations)


def test_evaluate_gates_regression_from_baseline() -> None:
    base = _make_metrics(aqr=1.0, frr=0.0)
    # AQR drops by 0.03 (1.0 -> 0.97). Even though 0.97 >= 0.95, maxDropFromBaseline is 0.01!
    curr = _make_metrics(aqr=0.97, frr=0.03)

    result = evaluate_gates(suite="pr", metrics=curr, baseline_metrics=base)
    assert result.passed is False
    assert any(v.rule == "maxDropFromBaseline" for v in result.violations)
    assert any(v.rule == "maxIncreaseFromBaseline" for v in result.violations)
