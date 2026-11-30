"""The actual CLI must reject absent or violated safety measurements."""

import pytest
from onmaru_eval.cli import main
from onmaru_eval.models import MetricWithCases


@pytest.mark.parametrize("safety", [None, (0, 0, 0.0), (1, 25, 0.04)])
def test_cli_fails_for_missing_empty_or_violated_safety(monkeypatch, safety):
    from onmaru_eval import cli

    original = cli.compute_flexibility_metrics

    def measured(results):
        metrics = original(results)
        value = None if safety is None else MetricWithCases(
            numerator=safety[0], denominator=safety[1], value=safety[2],
        )
        return metrics.model_copy(update={"safety_violation_rate": value})

    monkeypatch.setattr(cli, "compute_flexibility_metrics", measured)
    assert main(["run", "--suite", "pr"]) == 1
