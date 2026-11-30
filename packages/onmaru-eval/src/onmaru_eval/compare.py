"""Baseline report comparison for onmaru-eval."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from onmaru_eval.gates.evaluator import evaluate_gates, load_thresholds
from onmaru_eval.models import EvalReport
from onmaru_eval.reporting.json_report import load_json_report


def compare_reports(
    current_report: EvalReport,
    baseline_report: EvalReport,
    thresholds_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare current and baseline reports and evaluate regression limits."""
    config = thresholds_config or load_thresholds()
    gate_result = evaluate_gates(
        suite=current_report.suite,
        metrics=current_report.metrics,
        thresholds_config=config,
        baseline_metrics=baseline_report.metrics,
    )

    cur_m = current_report.metrics
    base_m = baseline_report.metrics

    def diff(curr: float, base: float) -> dict[str, Any]:
        delta = round(curr - base, 6)
        return {
            "current": curr,
            "baseline": base,
            "delta": delta,
            "percentChange": f"{'+' if delta > 0 else ''}{round(delta * 100, 2)}%",
        }

    comparison: dict[str, Any] = {
        "suite": current_report.suite,
        "currentTimestamp": current_report.timestamp,
        "baselineTimestamp": baseline_report.timestamp,
        "passed": gate_result.passed,
        "rulesChecked": gate_result.rules_checked,
        "violations": [v.model_dump(by_alias=True) for v in gate_result.violations],
        "metricsDiff": {
            "answerableQueryRate": diff(
                cur_m.answerable_query_rate.value, base_m.answerable_query_rate.value
            ),
            "falseRejectionRate": diff(
                cur_m.false_rejection_rate.value, base_m.false_rejection_rate.value
            ),
            "necessaryClarificationRate": diff(
                cur_m.clarification_rate.necessary.value,
                base_m.clarification_rate.necessary.value,
            ),
            "unnecessaryClarificationRate": diff(
                cur_m.clarification_rate.unnecessary.value,
                base_m.clarification_rate.unnecessary.value,
            ),
            "overallClarificationRate": diff(
                cur_m.clarification_rate.overall.value,
                base_m.clarification_rate.overall.value,
            ),
        },
    }
    return comparison


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare onmaru-eval reports against baseline.")
    parser.add_argument("--current", required=True, help="Path to current report JSON")
    parser.add_argument("--baseline", required=True, help="Path to baseline report JSON")
    parser.add_argument("--thresholds", default=None, help="Path to gates/thresholds.yaml")
    parser.add_argument("--output", default=None, help="Output comparison JSON path")

    args = parser.parse_args(argv)

    cur_report = load_json_report(args.current)
    base_report = load_json_report(args.baseline)
    thresholds = load_thresholds(args.thresholds) if args.thresholds else None

    result = compare_reports(cur_report, base_report, thresholds)

    if args.output:
        p = Path(args.output)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(result, indent=2), encoding="utf-8")

    status_symbol = "✅" if result["passed"] else "❌"
    print(f"{status_symbol} Baseline comparison: {'PASSED' if result['passed'] else 'FAILED'}")

    diffs = result["metricsDiff"]
    for name, item in diffs.items():
        print(f"  - {name}: {item['baseline']} -> {item['current']} ({item['percentChange']})")

    if not result["passed"]:
        print(f"\nViolations ({len(result['violations'])}):")
        for v in result["violations"]:
            print(f"  * {v['metric']} ({v['rule']}): {v['message']}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
