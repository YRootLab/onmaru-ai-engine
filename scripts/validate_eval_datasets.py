#!/usr/bin/env python3
"""Validation and leakage detection CLI script for OnMaru evaluation datasets (Issue #119)."""

from __future__ import annotations

import sys
from pathlib import Path

from onmaru_ai.evals.datasets import (
    DatasetIntegrityError,
    EvalDataset,
    check_dataset_leakage_and_integrity,
    validate_dataset_file,
)

ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = ROOT / "evals" / "datasets"

SUITE_NAMES = (
    "baseline_labeled.json",
    "operational_replay.json",
    "dialog_scenarios.json",
    "unanswerable.json",
    "safety.json",
)


def main() -> int:
    print(f"Validating evaluation datasets in {DATASETS_DIR}...")
    datasets: dict[str, EvalDataset] = {}

    for suite_filename in SUITE_NAMES:
        suite_path = DATASETS_DIR / suite_filename
        if not suite_path.is_file():
            print(f"FAIL: Missing expected dataset file: {suite_path}", file=sys.stderr)
            return 1
        try:
            ds = validate_dataset_file(suite_path)
            suite_key = suite_filename.removesuffix(".json")
            datasets[suite_key] = ds
            count = len(ds.items) if ds.items else len(ds.scenarios)
            kind = "items" if ds.items else "scenarios"
            print(f"  ✓ {suite_filename}: schema valid ({count} {kind})")
        except Exception as e:
            print(f"FAIL: Schema validation failed for {suite_filename}: {e}", file=sys.stderr)
            return 1

    try:
        results = check_dataset_leakage_and_integrity(datasets)
        print("\nIntegrity & Leakage Checks:")
        print(f"  ✓ Status: {results['status']}")
        print(f"  ✓ Total items: {results['total_items']}")
        print(f"  ✓ Total scenarios: {results['total_scenarios']}")
        print(f"  ✓ Total turns: {results['total_turns']}")
        print(f"  ✓ Unique identifiers: {results['unique_ids']}")
        print(f"  ✓ PII findings: {results['pii_findings']}")
        print("  ✓ Cross-split query leakage: 0")
        print("\nAll 5 evaluation datasets validated cleanly.")
        return 0
    except DatasetIntegrityError as die:
        print(f"\nFAIL: Dataset integrity error: {die}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
