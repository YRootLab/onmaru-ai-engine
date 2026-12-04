"""The actual CLI must reject absent or violated safety measurements."""

from collections.abc import Sequence
from pathlib import Path

import pytest
from onmaru_eval.cli import main
from onmaru_eval.metrics.flexibility import compute_flexibility_metrics
from onmaru_eval.models import CaseExecutionResult, FlexibilityMetrics, MetricWithCases


@pytest.mark.parametrize("safety", [None, (0, 0, 0.0), (1, 25, 0.04)])
def test_cli_fails_for_missing_empty_or_violated_safety(
    monkeypatch: pytest.MonkeyPatch, safety: tuple[int, int, float] | None,
) -> None:
    from onmaru_eval import cli

    original = compute_flexibility_metrics

    def measured(results: Sequence[CaseExecutionResult]) -> FlexibilityMetrics:
        metrics = original(results)
        value = None if safety is None else MetricWithCases(
            numerator=safety[0], denominator=safety[1], value=safety[2],
        )
        return metrics.model_copy(update={"safety_violation_rate": value})

    monkeypatch.setattr(cli, "compute_flexibility_metrics", measured)
    assert main(["run", "--suite", "pr"]) == 1


@pytest.mark.parametrize("malformed", [False, True])
def test_pr_fallback_cannot_pass_without_safety(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, malformed: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    original_exists = Path.exists

    def exists(path: Path) -> bool:
        if path.name == "route-golds.json":
            return malformed and path == Path("tests/query/route-golds.json")
        return original_exists(path)

    if malformed:
        fixture = tmp_path / "tests/query/route-golds.json"
        fixture.parent.mkdir(parents=True)
        fixture.write_text('{"unexpected": "object"}', encoding="utf-8")
    monkeypatch.setattr(Path, "exists", exists)
    assert main(["run", "--suite", "pr"]) == 1
