"""CLI entrypoint for onmaru-eval."""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from onmaru_eval.compare import compare_reports, generate_markdown_comparison
from onmaru_eval.corpus_runtime import SnapshotCorpusRuntime, run_public_a2
from onmaru_eval.dialog_cli import DialogRuntimeHook, dialog_command
from onmaru_eval.gates.evaluator import evaluate_gates, load_thresholds
from onmaru_eval.metrics.flexibility import compute_flexibility_metrics
from onmaru_eval.models import EvalReport
from onmaru_eval.offline import offline_runner
from onmaru_eval.reporting.json_report import export_json_report, load_json_report
from onmaru_eval.reporting.markdown_report import generate_markdown_report
from onmaru_eval.runners.dialog import DialogRunner
from onmaru_eval.runners.e2e import E2ERunner
from onmaru_eval.runners.plan import QueryPlannerRunner
from onmaru_eval.runners.qu import QueryUnderstandingRunner
from onmaru_eval.runners.retrieval import RetrievalRunner
from onmaru_eval.suites import load_suite_cases
from onmaru_eval.whole_corpus import load_public_a2


def _get_git_commit() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL
        )
        return out.decode("utf-8").strip()
    except Exception:
        return None


def run_command(args: argparse.Namespace) -> int:
    cases = load_suite_cases(suite=args.suite, input_path=args.input)

    runners_map: dict[str, Any] = {
        "qu": QueryUnderstandingRunner(),
        "plan": QueryPlannerRunner(),
        "retrieval": RetrievalRunner(),
        "e2e": E2ERunner(),
        "dialog": DialogRunner(),
    }
    if getattr(args, "offline_runtime", None):
        selected = getattr(args, "runners", None) or ["qu", "plan"]
        if "e2e" not in selected and "all" not in selected:
            print("Offline runtime requires the e2e runner", file=sys.stderr)
            return 1
        try:
            runners_map["e2e"] = offline_runner(Path(args.offline_runtime), cases)
        except (ValueError, OSError, KeyError) as error:
            print(f"Offline runtime configuration failed: {type(error).__name__}", file=sys.stderr)
            return 1
    requested = getattr(args, "runners", None) or ["qu", "plan"]
    if "all" in requested:
        requested = ["qu", "plan", "retrieval", "e2e", "dialog"]

    runner_summaries: dict[str, Any] = {}
    for r_name in requested:
        if r_name in runners_map:
            runner_summaries[r_name] = runners_map[r_name].run_suite(cases)

    # Compute overall flexibility metrics from plan runner results if present, else first runner
    primary_results = (
        runner_summaries["plan"].results
        if "plan" in runner_summaries
        else next(iter(runner_summaries.values())).results
    )
    flexibility_metrics = compute_flexibility_metrics(primary_results)

    # Baseline comparison metrics if provided
    base_report = None
    baseline_metrics = None
    if args.baseline:
        base_report = load_json_report(args.baseline)
        baseline_metrics = base_report.metrics

    thresholds_config = load_thresholds(args.thresholds) if args.thresholds else None
    gate_result = evaluate_gates(
        suite=args.suite,
        metrics=flexibility_metrics,
        thresholds_config=thresholds_config,
        baseline_metrics=baseline_metrics,
    )

    report = EvalReport(
        schemaVersion="onmaru-eval.v1",
        suite=args.suite,
        timestamp=datetime.datetime.now(datetime.UTC).isoformat(),
        commit=_get_git_commit(),
        metrics=flexibility_metrics,
        runners=runner_summaries,
        gate=gate_result,
    )

    if args.output:
        export_json_report(report, args.output)

    summary_md = generate_markdown_report(report)
    if base_report is not None:
        comp_result = compare_reports(report, base_report, thresholds_config)
        comp_md = generate_markdown_comparison(comp_result)
        summary_md = f"{summary_md}\n\n{comp_md}"

    if args.summary:
        p = Path(args.summary)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(summary_md, encoding="utf-8")

    print(summary_md)

    if not gate_result.passed and not args.no_gate:
        return 1
    if "e2e" in runner_summaries and runner_summaries["e2e"].failed_cases:
        return 1

    return 0


def compare_command(args: argparse.Namespace) -> int:
    cur_report = load_json_report(args.current)
    base_report = load_json_report(args.baseline)
    thresholds = load_thresholds(args.thresholds) if args.thresholds else None

    result = compare_reports(cur_report, base_report, thresholds)

    if args.output:
        p = Path(args.output)
        p.parent.mkdir(parents=True, exist_ok=True)
        import json

        p.write_text(json.dumps(result, indent=2), encoding="utf-8")

    if getattr(args, "summary", None):
        md_text = generate_markdown_comparison(result)
        sp = Path(args.summary)
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(md_text, encoding="utf-8")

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


def main(
    argv: list[str] | None = None, *, dialog_hook: DialogRuntimeHook | None = None,
    corpus_factory: Callable[[], AbstractContextManager[SnapshotCorpusRuntime]] | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="onmaru-eval",
        description="OnMaru regression evaluation and flexibility metrics runner.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    corpus_parser = subparsers.add_parser(
        "corpus", help="Audit the entire pinned public A2 corpus.",
    )
    corpus_parser.add_argument("--datasets", required=True)
    corpus_parser.add_argument("--output", required=True)
    dialog_parser = subparsers.add_parser("dialog", help="Replay closed public dialog scenarios.")
    dialog_parser.add_argument("--scenario", required=True)
    dialog_parser.add_argument("--offline-runtime", default=None)
    dialog_parser.add_argument("--output", default=None)
    dialog_parser.add_argument("--max-turns", type=int, default=8)
    dialog_parser.add_argument("--max-clarifications", type=int, default=3)

    # run command
    run_parser = subparsers.add_parser("run", help="Run evaluation suite.")
    run_parser.add_argument(
        "--suite",
        choices=["pr", "baseline", "a2", "merge", "nightly", "release"],
        default="pr",
        help="Evaluation suite to run (default: pr)",
    )
    run_parser.add_argument(
        "--runners",
        nargs="+",
        choices=["qu", "plan", "retrieval", "e2e", "dialog", "all"],
        default=["qu", "plan"],
        help="Runners to execute (default: qu plan)",
    )
    run_parser.add_argument("--input", default=None, help="Optional custom input cases JSON file")
    run_parser.add_argument("--offline-runtime", default=None,
                            help="Reviewed public runtime JSON; playback only")
    run_parser.add_argument("--output", default=None, help="Output JSON report path")
    run_parser.add_argument("--summary", default=None, help="Output Markdown report path")
    run_parser.add_argument(
        "--baseline", default=None, help="Baseline JSON report path to compare against"
    )
    run_parser.add_argument("--thresholds", default=None, help="Custom thresholds YAML file")
    run_parser.add_argument(
        "--no-gate",
        action="store_true",
        help="Do not fail with exit code 1 if thresholds are violated",
    )

    # compare command
    cmp_parser = subparsers.add_parser("compare", help="Compare two evaluation reports.")
    cmp_parser.add_argument("--current", required=True, help="Current report JSON path")
    cmp_parser.add_argument("--baseline", required=True, help="Baseline report JSON path")
    cmp_parser.add_argument("--thresholds", default=None, help="Custom thresholds YAML file")
    cmp_parser.add_argument("--output", default=None, help="Output diff comparison path")
    cmp_parser.add_argument(
        "--summary", default=None, help="Output diff comparison Markdown summary path"
    )

    args = parser.parse_args(argv)
    if corpus_factory is not None and args.command != "corpus":
        parser.error("Python corpus factory is only supported for the corpus command")
    if args.command == "corpus":
        if dialog_hook is not None:
            parser.error("Dialog hook cannot configure a corpus runtime")
        # Python-only harness capability. No CLI/env DSN, materialized input or live factory.
        output = Path(args.output)
        try:
            if output.resolve().is_relative_to(Path(args.datasets).resolve()):
                raise ValueError("Report output cannot overwrite public corpus inputs")
            output.unlink(missing_ok=True)
            if corpus_factory is None:
                print("A typed disposable snapshot runtime is required", file=sys.stderr)
                return 1
            corpus = load_public_a2(Path(args.datasets))
            report = run_public_a2(corpus, corpus_factory)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(
                report, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2,
            ) + "\n", encoding="utf-8")
            return int(report["exitCode"])
        except Exception as exc:
            print(f"Public corpus evaluation failed: {type(exc).__name__}", file=sys.stderr)
            return 1
    if args.command == "dialog":
        return dialog_command(args, dialog_hook)
    if dialog_hook is not None:
        parser.error("Python dialog hook is only supported for the dialog command")

    if args.command == "run":
        return run_command(args)
    elif args.command == "compare":
        return compare_command(args)

    return 0


if __name__ == "__main__":
    sys.exit(main())
