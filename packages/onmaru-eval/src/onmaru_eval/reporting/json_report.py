"""JSON report export for onmaru-eval."""

from __future__ import annotations

import json
from pathlib import Path

from onmaru_eval.models import EvalReport


def export_json_report(report: EvalReport, output_path: Path | str) -> None:
    """Export EvalReport to formatted JSON file."""
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    content = report.model_dump_json(by_alias=True, indent=2)
    p.write_text(content, encoding="utf-8")


def load_json_report(input_path: Path | str) -> EvalReport:
    """Load EvalReport from JSON file."""
    p = Path(input_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    return EvalReport.model_validate(data)
