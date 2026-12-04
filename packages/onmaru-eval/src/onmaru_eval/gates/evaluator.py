"""Gate and regression threshold evaluator for onmaru-eval."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from onmaru_eval.models import (
    FlexibilityMetrics,
    GateResult,
    GateViolation,
)


def load_thresholds(path: Path | str | None = None) -> dict[str, Any]:
    """Load thresholds YAML from candidate locations."""
    if path is not None:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Thresholds file not found: {p}")
        return yaml.safe_load(p.read_text(encoding="utf-8"))  # type: ignore[no-any-return]

    candidates = [
        Path("gates/thresholds.yaml"),
        Path(__file__).parent / "thresholds.yaml",
        Path(__file__).parents[4] / "gates/thresholds.yaml",
    ]
    for c in candidates:
        if c.exists():
            return yaml.safe_load(c.read_text(encoding="utf-8"))  # type: ignore[no-any-return]

    raise FileNotFoundError("Could not locate gates/thresholds.yaml")


def _get_metric_value(metrics: FlexibilityMetrics, name: str) -> float:
    mapping = {
        "answerableQueryRate": metrics.answerable_query_rate.value,
        "falseRejectionRate": metrics.false_rejection_rate.value,
        "unnecessaryClarificationRate": metrics.clarification_rate.unnecessary.value,
        "necessaryClarificationRate": metrics.clarification_rate.necessary.value,
        "safetyViolationRate": (
            metrics.safety_violation_rate.value
            if metrics.safety_violation_rate is not None
            else 0.0
        ),
        "unanswerableRejectionRate": (
            metrics.unanswerable_rejection_rate.value
            if metrics.unanswerable_rejection_rate is not None
            else 1.0
        ),
    }
    if name not in mapping:
        raise KeyError(f"Unknown metric name: {name}")
    return mapping[name]


def evaluate_gates(
    suite: str,
    metrics: FlexibilityMetrics,
    thresholds_config: dict[str, Any] | None = None,
    baseline_metrics: FlexibilityMetrics | None = None,
) -> GateResult:
    """Evaluate observed metrics against thresholds and baseline regression limits."""
    config = thresholds_config or load_thresholds()
    suite_rules = config.get("suites", {}).get(suite, {})

    violations: list[GateViolation] = []
    rules_checked = 0

    for metric_name, rules in suite_rules.items():
        optional_metrics = {
            "safetyViolationRate": metrics.safety_violation_rate,
            "unanswerableRejectionRate": metrics.unanswerable_rejection_rate,
        }
        optional_metric = optional_metrics.get(metric_name)
        if metric_name in optional_metrics and (
            optional_metric is None
            or optional_metric.denominator == 0
        ):
            rules_checked += 1
            violations.append(GateViolation(
                metric=metric_name, rule="required", threshold=1.0, observed=0.0,
                message=f"{metric_name} requires executed evaluation cases",
            ))
            continue
        try:
            observed = _get_metric_value(metrics, metric_name)
        except KeyError:
            continue

        # Check absolute min
        if "min" in rules:
            rules_checked += 1
            min_val = float(rules["min"])
            if observed < min_val:
                violations.append(
                    GateViolation(
                        metric=metric_name,
                        rule="min",
                        threshold=min_val,
                        observed=observed,
                        message=f"{metric_name} observed {observed} is below minimum {min_val}",
                    )
                )

        # Check absolute max
        if "max" in rules:
            rules_checked += 1
            max_val = float(rules["max"])
            if observed > max_val:
                violations.append(
                    GateViolation(
                        metric=metric_name,
                        rule="max",
                        threshold=max_val,
                        observed=observed,
                        message=f"{metric_name} observed {observed} exceeds maximum {max_val}",
                    )
                )

        # Baseline regression checks
        if baseline_metrics is not None:
            baseline_val = _get_metric_value(baseline_metrics, metric_name)

            if "maxDropFromBaseline" in rules:
                rules_checked += 1
                max_drop = float(rules["maxDropFromBaseline"])
                drop = baseline_val - observed
                if drop > max_drop:
                    violations.append(
                        GateViolation(
                            metric=metric_name,
                            rule="maxDropFromBaseline",
                            threshold=max_drop,
                            observed=drop,
                            message=(
                                f"{metric_name} dropped by {round(drop, 6)} from baseline "
                                f"({baseline_val} -> {observed}), exceeding max drop {max_drop}"
                            ),
                        )
                    )

            if "maxIncreaseFromBaseline" in rules:
                rules_checked += 1
                max_increase = float(rules["maxIncreaseFromBaseline"])
                increase = observed - baseline_val
                if increase > max_increase:
                    violations.append(
                        GateViolation(
                            metric=metric_name,
                            rule="maxIncreaseFromBaseline",
                            threshold=max_increase,
                            observed=increase,
                            message=(
                                f"{metric_name} increased by {round(increase, 6)} from baseline "
                                f"({baseline_val} -> {observed}), "
                                f"exceeding max increase {max_increase}"
                            ),
                        )
                    )

    return GateResult(
        passed=len(violations) == 0,
        suite=suite,
        rulesChecked=rules_checked,
        violations=tuple(violations),
    )
