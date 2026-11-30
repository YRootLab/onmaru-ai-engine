"""Suite definitions and dataset loaders for onmaru-eval."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from onmaru_eval.models import CaseExpected, EvaluationCase


def convert_gold_entry_to_case(entry: dict[str, Any], suite_name: str = "pr") -> EvaluationCase:
    """Convert route-gold entry into an EvaluationCase."""
    case_id = str(entry.get("name") or entry.get("id") or entry["query"])
    query = str(entry["query"])
    route = entry.get("route")
    reason = entry.get("reason")
    context = dict(entry.get("context", {}))
    authority_bounds = dict(entry.get("authorityBounds", {}))

    is_clarify = (route == "CLARIFY_OR_SCOPE") or (reason is not None)
    is_answerable = not is_clarify

    expected = CaseExpected(
        status="CLARIFY" if is_clarify else "INTERPRETED",
        route=route,
        retrievalMode=entry.get("mode"),
        operation=entry.get("operation"),
        targets=tuple(entry.get("targets", ())),
        positive=tuple(entry.get("positive", ())),
        negative=tuple(entry.get("negative", ())),
        fields=tuple(entry.get("fields", ())),
        regions=tuple(entry.get("regions", ())),
        pins=tuple(entry.get("pins", ())),
        excludes=tuple(entry.get("excludes", ())),
        reason=reason,
        necessary=is_clarify,
    )

    tags = [suite_name]
    if route:
        tags.append(str(route))

    return EvaluationCase(
        id=case_id,
        query=query,
        context=context,
        authorityBounds=authority_bounds,
        expected=expected,
        isAnswerable=is_answerable,
        tags=tuple(tags),
    )


def load_suite_cases(
    suite: str = "pr",
    input_path: Path | str | None = None,
) -> tuple[EvaluationCase, ...]:
    """Load evaluation cases for a suite from a file or fallback to route-golds."""
    if input_path is not None:
        path = Path(input_path)
        if not path.exists():
            raise FileNotFoundError(f"Input file not found: {path}")
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and "cases" in raw:
            raw = raw["cases"]
        if not isinstance(raw, list):
            raise ValueError(f"Expected list of cases in {path}")
        return tuple(convert_gold_entry_to_case(item, suite) for item in raw)

    # Search for route-golds.json in candidate locations
    candidates = [
        Path("tests/query/route-golds.json"),
        Path(__file__).parents[4] / "tests/query/route-golds.json",
        Path("route-golds.json"),
    ]
    for c in candidates:
        if c.exists():
            data = json.loads(c.read_text(encoding="utf-8"))
            if isinstance(data, list):
                all_cases = [convert_gold_entry_to_case(item, suite) for item in data]
                if suite == "pr":
                    # PR suite runs all canonical route golds
                    return tuple(all_cases)
                elif suite == "merge":
                    return tuple(all_cases)
                else:
                    return tuple(all_cases)

    # Fallback minimal hardcoded gold cases if route-golds.json cannot be found
    return _fallback_cases()


def _fallback_cases() -> tuple[EvaluationCase, ...]:
    return (
        EvaluationCase(
            id="sql-sample",
            query="경복궁 주소",
            expected=CaseExpected(
                status="INTERPRETED",
                route="SQL_ONLY",
                targets=("p1",),
                fields=("PUBLIC_ADDRESS",),
            ),
            isAnswerable=True,
        ),
        EvaluationCase(
            id="dense-sample",
            query="조용한 곳 추천",
            expected=CaseExpected(
                status="INTERPRETED",
                route="DENSE_ONLY",
                positive=("QUIET",),
            ),
            isAnswerable=True,
        ),
        EvaluationCase(
            id="hybrid-sample",
            query="전주에서 조용한 한옥 3곳",
            expected=CaseExpected(
                status="INTERPRETED",
                route="HYBRID",
                positive=("QUIET", "HANOK"),
                regions=("JEONJU",),
            ),
            isAnswerable=True,
        ),
        EvaluationCase(
            id="clarify-sample",
            query="중앙시장 알려줘",
            expected=CaseExpected(
                status="CLARIFY",
                route="CLARIFY_OR_SCOPE",
                reason="AMBIGUOUS_TARGET",
                necessary=True,
            ),
            isAnswerable=False,
        ),
    )
