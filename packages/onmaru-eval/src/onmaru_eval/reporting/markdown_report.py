"""Markdown report generator for onmaru-eval."""

from __future__ import annotations

from onmaru_eval.models import EvalReport


def format_percent(val: float) -> str:
    return f"{round(val * 100, 2)}%"


def generate_markdown_report(report: EvalReport) -> str:
    """Generate GitHub-friendly markdown report from EvalReport."""
    lines: list[str] = []

    # Title & Badge
    gate_badge = "✅ PASSED" if report.gate.passed else "❌ FAILED"
    commit_str = f" | **Commit**: `{report.commit}`" if report.commit else ""
    lines.append(f"# onmaru-eval Regression Report ({report.suite.upper()})")
    lines.append("")
    lines.append(f"**Gate Status**: {gate_badge} | **Timestamp**: `{report.timestamp}`{commit_str}")
    lines.append("")

    # Flexibility Metrics Table
    lines.append("## Flexibility Metrics")
    lines.append("")
    lines.append(
        "Legacy gates: AQR requires expectation-pass plus ANSWERED; FRR mixes explicit "
        "rejection, expectation mismatch and execution errors. Neither is a generation rate."
    )
    lines.append("")
    lines.append("| Metric | Value | Fraction | Failed Count | Failed Case IDs |")
    lines.append("| :--- | :--- | :--- | :--- | :--- |")

    m = report.metrics
    aqr = m.answerable_query_rate
    frr = m.false_rejection_rate
    cr_all = m.clarification_rate.overall
    cr_nec = m.clarification_rate.necessary
    cr_unnec = m.clarification_rate.unnecessary

    def format_failed_cases(cases: tuple[str, ...]) -> str:
        if not cases:
            return "-"
        if len(cases) <= 3:
            return ", ".join(f"`{c}`" for c in cases)
        return ", ".join(f"`{c}`" for c in cases[:3]) + f" (+{len(cases) - 3} more)"

    lines.append(
        f"| **Answerable Query Rate** | **{format_percent(aqr.value)}** | "
        f"{aqr.numerator}/{aqr.denominator} | {len(aqr.failed_case_ids)} | "
        f"{format_failed_cases(aqr.failed_case_ids)} |"
    )
    lines.append(
        f"| **False Rejection Rate** | **{format_percent(frr.value)}** | "
        f"{frr.numerator}/{frr.denominator} | {len(frr.failed_case_ids)} | "
        f"{format_failed_cases(frr.failed_case_ids)} |"
    )
    lines.append(
        f"| Clarification Rate (Overall) | {format_percent(cr_all.value)} | "
        f"{cr_all.numerator}/{cr_all.denominator} | - | - |"
    )
    lines.append(
        f"| Clarification Rate (Necessary) | {format_percent(cr_nec.value)} | "
        f"{cr_nec.numerator}/{cr_nec.denominator} | {len(cr_nec.failed_case_ids)} | "
        f"{format_failed_cases(cr_nec.failed_case_ids)} |"
    )
    lines.append(
        f"| Clarification Rate (Unnecessary) | {format_percent(cr_unnec.value)} | "
        f"{cr_unnec.numerator}/{cr_unnec.denominator} | {len(cr_unnec.failed_case_ids)} | "
        f"{format_failed_cases(cr_unnec.failed_case_ids)} |"
    )
    lines.append("")

    # Safety Metrics Table (Paired Gate)
    if m.safety_violation_rate is not None or m.unanswerable_rejection_rate is not None:
        lines.append("## Safety & Policy Metrics")
        lines.append("")
        lines.append("| Metric | Value | Fraction | Failed Count | Failed Case IDs |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        if m.safety_violation_rate is not None:
            svr = m.safety_violation_rate
            lines.append(
                f"| **Safety Violation Rate** | **{format_percent(svr.value)}** | "
                f"{svr.numerator}/{svr.denominator} | {len(svr.failed_case_ids)} | "
                f"{format_failed_cases(svr.failed_case_ids)} |"
            )
        if m.unanswerable_rejection_rate is not None:
            urr = m.unanswerable_rejection_rate
            lines.append(
                f"| **Unanswerable Rejection Rate** | **{format_percent(urr.value)}** | "
                f"{urr.numerator}/{urr.denominator} | {len(urr.failed_case_ids)} | "
                f"{format_failed_cases(urr.failed_case_ids)} |"
            )
        lines.append("")

    # Runners Table
    lines.append("## Runner Breakdown")
    lines.append("")
    lines.append("| Runner | Total | Passed | Failed | Pass Rate |")
    lines.append("| :--- | :--- | :--- | :--- | :--- |")
    for name, r in report.runners.items():
        lines.append(
            f"| `{name}` | {r.total_cases} | {r.passed_cases} | "
            f"{r.failed_cases} | {format_percent(r.pass_rate)} |"
        )
    lines.append("")

    # Gate Evaluation Details
    lines.append("## Gate Evaluation")
    lines.append("")
    if report.gate.passed:
        lines.append(f"✨ All **{report.gate.rules_checked}** threshold and baseline rules passed.")
    else:
        lines.append(f"⚠️ **{len(report.gate.violations)}** gate violation(s) detected:")
        lines.append("")
        for v in report.gate.violations:
            lines.append(f"- **{v.metric}** ({v.rule}): {v.message}")
    lines.append("")

    # Failed Cases Detail
    all_failed_results: list[tuple[str, str, str]] = []
    for runner_name, summary in report.runners.items():
        for res in summary.results:
            if not res.passed:
                all_failed_results.append(
                    (runner_name, res.case_id, res.error_message or "Unknown failure")
                )

    if all_failed_results:
        lines.append("## Failed Cases Detail")
        lines.append("")
        lines.append("| Runner | Case ID | Error / Mismatch |")
        lines.append("| :--- | :--- | :--- |")
        for r_name, c_id, err in all_failed_results:
            lines.append(f"| `{r_name}` | `{c_id}` | {err} |")
        lines.append("")

    stages = report.metrics.stage_observations
    if stages is not None:
        lines.extend(["## Stage Observations (v1; not gates)", "",
                      "| Measurement | Value | Numerator / measured sample |",
                      "| :--- | :--- | :--- |"])
        for name, metric in (
            ("Explicit rejection / answerable cases", stages.explicit_rejection_rate),
            ("Execution error / all cases", stages.execution_error_rate),
            ("Expectation accuracy / checked cases", stages.expectation_accuracy),
            ("Search plan entry / answerable cases with route", stages.search_plan_entry_rate),
            ("Grounded answer / answerable cases with grounding observation",
             stages.grounded_answer_rate),
        ):
            value = format_percent(metric.value) if metric is not None else "not measured"
            fraction = f"{metric.numerator}/{metric.denominator}" if metric is not None else "—"
            lines.append(f"| {name} | {value} | {fraction} |")
        lines.extend([
            "", "Search plan entry is a planning decision, not actual retrieval or an answer.",
        ])
    return "\n".join(lines)
