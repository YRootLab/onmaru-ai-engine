#!/usr/bin/env python3
"""Dataset generator and synchronizer for OnMaru evaluation suites (Issue #119).

Generates baseline_labeled.json from evals/journey-eval-baseline-100-v1.json and validates
all 5 evaluation suites in evals/datasets/.
"""

from __future__ import annotations

import json
from pathlib import Path

from onmaru_ai.evals.datasets import (
    EvalDataset,
    EvalItem,
    ExpectedPlace,
    RequiredSlots,
    check_dataset_leakage_and_integrity,
    validate_dataset_file,
    validate_dataset_schema,
)

ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = ROOT / "evals" / "datasets"
BASELINE_V1_PATH = ROOT / "evals" / "journey-eval-baseline-100-v1.json"

THEME_MAP: dict[int, list[str]] = {
    0: ["HANOK", "QUIET", "WALKABLE"],
    1: ["TRADITIONAL_TEA", "QUIET", "CULTURAL_PRACTICE"],
    2: ["HANOK", "QUIET", "WALKABLE"],
    3: ["HISTORY", "HISTORICAL_SIGNIFICANCE", "ARCHITECTURE"],
    4: ["JOSEON_PERIOD", "HANOK", "HISTORY"],
    5: ["TRADITIONAL_MARKET", "LIVELY"],
    6: ["QUIET", "WALKABLE"],
    7: ["JOSEON_PERIOD", "ARCHITECTURE", "QUIET"],
    8: ["HISTORY", "HISTORICAL_SIGNIFICANCE", "WALKABLE"],
    9: ["WALKABLE", "VISIT_POINT"],
}

MODIFIER_MAP: dict[int, list[str]] = {
    0: ["FAMILY"],
    1: ["DAY_TRIP"],
    2: ["FAMILY", "QUIET"],
    3: ["K_CONTENT", "QUIET"],
    4: ["RAINY_DAY", "QUIET"],
    5: ["SOLO", "QUIET"],
    6: ["HISTORICAL_SIGNIFICANCE", "VISIT_POINT"],
    7: ["COUPLE"],
    8: ["CULTURAL_PRACTICE", "VISIT_POINT"],
    9: ["SEASONAL", "VISIT_POINT"],
}


def build_baseline_labeled_dataset() -> EvalDataset:
    data = json.loads(BASELINE_V1_PATH.read_text(encoding="utf-8"))
    items: list[EvalItem] = []

    for idx, c in enumerate(data["cases"]):
        group_idx = idx // 10
        mod_idx = idx % 10
        whats = list(dict.fromkeys(THEME_MAP[group_idx] + MODIFIER_MAP[mod_idx]))
        places = [
            ExpectedPlace(
                place_id=r["ref"],
                tier="TIER_1" if r.get("grade") == 2 else "TIER_2",
            )
            for r in c["gold"].get("relevance", [])
        ]

        items.append(
            EvalItem(
                id=c["id"],
                query=c["gold"]["query"],
                answerable=True,
                required_slots=RequiredSlots(
                    where=c["gold"].get("regionCode"),
                    what=whats,
                    ref=None,
                    not_=[],
                ),
                clarification_needed=False,
                expected_places=places,
                expected_operation="RECOMMEND",
                category="baseline_journey",
                notes=f"Dev baseline case {c['id']} annotated with answerable and slot labels.",
            )
        )

    return EvalDataset.model_validate(
        {
            "schemaVersion": "eval-dataset.v1",
            "datasetName": "baseline_labeled",
            "version": "1.0.0",
            "description": (
                "100 dev baseline queries annotated with answerability, slots, and places."
            ),
            "items": items,
        }
    )


def main() -> None:
    DATASETS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Update baseline_labeled.json
    baseline_ds = build_baseline_labeled_dataset()
    baseline_path = DATASETS_DIR / "baseline_labeled.json"
    dumped = baseline_ds.model_dump(by_alias=True, exclude_none=True)
    validate_dataset_schema(dumped)
    baseline_path.write_text(
        json.dumps(dumped, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Generated {baseline_path} (100 items)")

    # 2. Re-validate all datasets in directory
    suites = [
        "baseline_labeled.json",
        "operational_replay.json",
        "dialog_scenarios.json",
        "unanswerable.json",
        "safety.json",
    ]
    loaded: dict[str, EvalDataset] = {}
    for filename in suites:
        filepath = DATASETS_DIR / filename
        ds = validate_dataset_file(filepath)
        loaded[filename.removesuffix(".json")] = ds
        count = len(ds.items) if ds.items else len(ds.scenarios)
        kind = "items" if ds.items else "scenarios"
        print(f"Validated {filename}: {count} {kind}")

    # 3. Leakage and integrity check
    report = check_dataset_leakage_and_integrity(loaded)
    print(f"All datasets pass integrity check: {report['status']}")


if __name__ == "__main__":
    main()
