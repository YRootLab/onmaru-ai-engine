"""Unit tests for CLI commands and baseline comparison tool."""

from pathlib import Path

from onmaru_eval.cli import main
from onmaru_eval.compare import compare_reports
from onmaru_eval.reporting.json_report import load_json_report


def test_cli_run_pr_suite(tmp_path: Path) -> None:
    json_path = tmp_path / "report.json"
    md_path = tmp_path / "summary.md"

    exit_code = main(
        [
            "run",
            "--suite",
            "pr",
            "--output",
            str(json_path),
            "--summary",
            str(md_path),
        ]
    )

    assert exit_code == 0
    assert json_path.exists()
    assert md_path.exists()

    report = load_json_report(json_path)
    assert report.suite == "pr"
    assert report.metrics.answerable_query_rate.value >= 0.95
    assert report.gate.passed is True

    summary = md_path.read_text(encoding="utf-8")
    assert "# onmaru-eval Regression Report" in summary
    assert "Answerable Query Rate" in summary


def test_cli_compare(tmp_path: Path) -> None:
    rep1_path = tmp_path / "rep1.json"
    rep2_path = tmp_path / "rep2.json"

    # Generate first report
    main(["run", "--suite", "pr", "--output", str(rep1_path)])
    # Generate second report
    main(["run", "--suite", "pr", "--output", str(rep2_path)])

    exit_code = main(
        [
            "compare",
            "--current",
            str(rep1_path),
            "--baseline",
            str(rep2_path),
        ]
    )
    assert exit_code == 0


def test_compare_reports_regression(tmp_path: Path) -> None:
    rep_path = tmp_path / "rep.json"
    main(["run", "--suite", "pr", "--output", str(rep_path)])

    baseline = load_json_report(rep_path)
    current = load_json_report(rep_path)

    # Artificially modify current to simulate regression
    degraded_metrics = current.metrics.model_copy(
        update={
            "answerable_query_rate": current.metrics.answerable_query_rate.model_copy(
                update={"value": 0.80}
            )
        }
    )
    degraded_report = current.model_copy(update={"metrics": degraded_metrics})

    result = compare_reports(degraded_report, baseline)
    assert result["passed"] is False
    assert len(result["violations"]) > 0


def test_cli_run_baseline_suite(tmp_path: Path) -> None:
    json_path = tmp_path / "baseline_report.json"
    md_path = tmp_path / "baseline_summary.md"

    exit_code = main(
        [
            "run",
            "--suite",
            "baseline",
            "--output",
            str(json_path),
            "--summary",
            str(md_path),
            "--no-gate",
        ]
    )

    assert exit_code == 0
    assert json_path.exists()
    assert md_path.exists()

    report = load_json_report(json_path)
    assert report.suite == "baseline"
    assert report.metrics.safety_violation_rate is not None
    assert report.metrics.unanswerable_rejection_rate is not None


def test_cli_compare_with_summary(tmp_path: Path) -> None:
    rep_path = tmp_path / "rep.json"
    summary_path = tmp_path / "comp_summary.md"

    main(["run", "--suite", "pr", "--output", str(rep_path)])

    exit_code = main(
        [
            "compare",
            "--current",
            str(rep_path),
            "--baseline",
            str(rep_path),
            "--summary",
            str(summary_path),
        ]
    )

    assert exit_code == 0
    assert summary_path.exists()
    content = summary_path.read_text(encoding="utf-8")
    assert "## 📊 onmaru-eval Comparison vs Baseline" in content
    assert "answerableQueryRate" in content
