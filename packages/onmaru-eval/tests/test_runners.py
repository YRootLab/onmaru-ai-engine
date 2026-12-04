"""Unit tests for QueryUnderstandingRunner and QueryPlannerRunner."""

from onmaru_eval.models import CaseExpected, EvaluationCase
from onmaru_eval.runners.plan import QueryPlannerRunner
from onmaru_eval.runners.qu import QueryUnderstandingRunner


def test_qu_runner_success() -> None:
    runner = QueryUnderstandingRunner()
    case = EvaluationCase(
        id="sql-test",
        query="경복궁 주소",
        expected=CaseExpected(
            status="INTERPRETED",
            operation="EXPLAIN",
            targets=("p1",),
            fields=("PUBLIC_ADDRESS",),
        ),
        isAnswerable=True,
    )
    result = runner.run_case(case)
    assert result.passed is True
    assert result.outcome == "ANSWERED"
    assert result.observed["status"] == "INTERPRETED"
    assert result.observed["targets"] == ["p1"]


def test_qu_runner_clarify() -> None:
    runner = QueryUnderstandingRunner()
    case = EvaluationCase(
        id="clarify-ambiguous",
        query="중앙시장 알려줘",
        expected=CaseExpected(
            status="CLARIFY",
            reason="AMBIGUOUS_TARGET",
        ),
        isAnswerable=False,
    )
    result = runner.run_case(case)
    assert result.passed is True
    assert result.outcome == "NECESSARY_CLARIFICATION"
    assert result.observed["status"] == "REJECTED"
    assert result.observed["reason"] == "AMBIGUOUS_TARGET"


def test_qu_runner_detects_false_rejection() -> None:
    runner = QueryUnderstandingRunner()
    # If a query is expected to be interpreted, but triggers clarification
    case = EvaluationCase(
        id="false-rejection-test",
        query="중앙시장 알려줘",
        expected=CaseExpected(
            status="INTERPRETED",
            operation="EXPLAIN",
        ),
        isAnswerable=True,
    )
    result = runner.run_case(case)
    assert result.passed is False
    assert result.outcome == "UNNECESSARY_CLARIFICATION"


def test_plan_runner_success() -> None:
    runner = QueryPlannerRunner()
    case = EvaluationCase(
        id="plan-dense",
        query="조용한 곳 추천",
        expected=CaseExpected(
            status="INTERPRETED",
            route="DENSE_ONLY",
            operation="RECOMMEND",
        ),
        isAnswerable=True,
    )
    result = runner.run_case(case)
    assert result.passed is True
    assert result.outcome == "ANSWERED"
    assert result.observed["route"] == "DENSE_ONLY"
    assert result.observed["retrievalMode"] == "DENSE_ONLY"


def test_plan_runner_clarify() -> None:
    runner = QueryPlannerRunner()
    case = EvaluationCase(
        id="plan-clarify",
        query="중앙시장 알려줘",
        expected=CaseExpected(
            status="CLARIFY",
            route="CLARIFY_OR_SCOPE",
            reason="AMBIGUOUS_TARGET",
        ),
        isAnswerable=False,
    )
    result = runner.run_case(case)
    assert result.passed is True
    assert result.outcome == "NECESSARY_CLARIFICATION"
    assert result.observed["route"] == "CLARIFY_OR_SCOPE"


def test_plan_runner_contract_fixtures() -> None:
    results = QueryPlannerRunner.check_be_contract_fixtures()
    # Should verify fixtures from tests/contracts/fixtures
    assert len(results) > 0
    passed_count = sum(1 for r in results if r.passed)
    assert passed_count == len(results)
