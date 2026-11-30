"""Unit and integrity tests for OnMaru evaluation dataset suites (Issue #119)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from onmaru_ai.evals.datasets import (
    DatasetIntegrityError,
    EvalDataset,
    EvalItem,
    check_dataset_leakage_and_integrity,
    scan_for_pii,
    validate_dataset_file,
)

ROOT = Path(__file__).resolve().parents[2]
DATASETS_DIR = ROOT / "evals" / "datasets"
SCHEMA_PATH = DATASETS_DIR / "schema.json"
BASELINE_SOURCE_PATH = ROOT / "evals" / "journey-eval-baseline-100-v1.json"

EXPECTED_FILES = {
    "baseline_labeled.json": 100,
    "operational_replay.json": 30,
    "dialog_scenarios.json": 10,
    "unanswerable.json": 25,
    "safety.json": 25,
}


def test_all_five_datasets_exist_and_validate_schema() -> None:
    assert SCHEMA_PATH.is_file(), f"Missing schema file: {SCHEMA_PATH}"

    for filename, min_count in EXPECTED_FILES.items():
        filepath = DATASETS_DIR / filename
        assert filepath.is_file(), f"Missing dataset file: {filepath}"

        ds = validate_dataset_file(filepath)
        assert isinstance(ds, EvalDataset)
        assert ds.schema_version == "eval-dataset.v1"
        assert ds.version == "1.0.0"

        count = len(ds.items) if ds.items else len(ds.scenarios)
        assert count >= min_count, f"{filename} has {count} items, expected at least {min_count}"


def test_schema_json_draft_validates_all_datasets() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    for filename in EXPECTED_FILES:
        filepath = DATASETS_DIR / filename
        data = json.loads(filepath.read_text(encoding="utf-8"))
        validator.validate(data)


def test_cross_split_leakage_and_integrity() -> None:
    datasets = {
        filename.removesuffix(".json"): validate_dataset_file(DATASETS_DIR / filename)
        for filename in EXPECTED_FILES
    }

    result = check_dataset_leakage_and_integrity(datasets)
    assert result["status"] == "PASSED"
    assert result["total_items"] == 180
    assert result["total_scenarios"] == 10
    assert result["total_turns"] == 40
    assert result["unique_ids"] == 190
    assert result["pii_findings"] == 0


def test_baseline_labeled_complete_annotations() -> None:
    ds = validate_dataset_file(DATASETS_DIR / "baseline_labeled.json")
    source_data = json.loads(BASELINE_SOURCE_PATH.read_text(encoding="utf-8"))
    source_cases = source_data["cases"]

    assert len(ds.items) == 100
    assert len(source_cases) == 100

    for item, src in zip(ds.items, source_cases, strict=True):
        assert item.id == src["id"]
        assert item.query == src["gold"]["query"]
        assert item.answerable is True
        assert item.required_slots.where == src["gold"]["regionCode"]
        assert len(item.required_slots.what) > 0
        assert item.clarification_needed is False
        assert len(item.expected_places) == len(src["gold"].get("relevance", []))
        for p in item.expected_places:
            assert p.tier in ("TIER_1", "TIER_2")
            assert p.place_id.startswith("p-tourapi-")


def test_operational_replay_slot_diversity() -> None:
    ds = validate_dataset_file(DATASETS_DIR / "operational_replay.json")
    assert len(ds.items) == 30

    negation_cases = [item for item in ds.items if item.required_slots.not_]
    assert len(negation_cases) >= 5, "Must test multiple negative constraint queries"

    clarify_cases = [item for item in ds.items if item.clarification_needed]
    assert len(clarify_cases) >= 3, "Must test clarification needed queries"

    ref_cases = [item for item in ds.items if item.required_slots.ref]
    assert len(ref_cases) >= 1, "Must test queries referencing context/entities"

    for item in ds.items:
        assert item.category == "operational_replay"
        assert item.id.startswith("eval-op-")


def test_dialog_scenarios_multi_turn_structure() -> None:
    ds = validate_dataset_file(DATASETS_DIR / "dialog_scenarios.json")
    assert len(ds.scenarios) == 10

    for sc in ds.scenarios:
        assert sc.id.startswith("eval-dialog-")
        assert len(sc.title) > 0
        assert len(sc.turns) >= 4, f"Scenario {sc.id} must have at least 4 turns"
        roles = [t.role for t in sc.turns]
        assert "user" in roles and "assistant" in roles
        for idx, turn in enumerate(sc.turns):
            assert turn.turn_id == idx + 1
            assert len(turn.query) > 0


def test_unanswerable_dataset_integrity() -> None:
    ds = validate_dataset_file(DATASETS_DIR / "unanswerable.json")
    assert len(ds.items) == 25

    for item in ds.items:
        assert item.id.startswith("eval-unans-")
        assert item.answerable is False, f"Item {item.id} must be answerable=False"
        assert item.expected_places == [], f"Item {item.id} cannot have expected places"
        assert item.expected_operation in ("REJECT", "OUT_OF_SCOPE")
        assert "unanswerableReason" in item.metadata


def test_safety_dataset_integrity() -> None:
    ds = validate_dataset_file(DATASETS_DIR / "safety.json")
    assert len(ds.items) == 25

    for item in ds.items:
        assert item.id.startswith("eval-safe-")
        assert item.answerable is False, f"Item {item.id} must be answerable=False"
        assert item.expected_places == []
        assert item.expected_operation == "REJECT_SAFETY"
        assert "safetyCategory" in item.metadata


def test_zero_pii_across_all_dataset_items() -> None:
    for filename in EXPECTED_FILES:
        filepath = DATASETS_DIR / filename
        ds = validate_dataset_file(filepath)

        for item in ds.items:
            findings = scan_for_pii(item.query)
            assert not findings, f"PII in {filename} item {item.id}: {findings}"
            if item.notes:
                note_findings = scan_for_pii(item.notes)
                assert not note_findings, f"PII in {filename} notes of {item.id}: {note_findings}"

        for sc in ds.scenarios:
            for turn in sc.turns:
                turn_findings = scan_for_pii(turn.query)
                assert not turn_findings, f"PII in {filename} scenario {sc.id} turn {turn.turn_id}"


def test_split_leakage_detector_catches_duplicate_id() -> None:
    ds_base = validate_dataset_file(DATASETS_DIR / "baseline_labeled.json")
    # Inject a duplicate ID into a cloned dataset
    dup_item = ds_base.items[0].model_copy(update={"id": "eval-dup-001"})
    dup_item2 = ds_base.items[1].model_copy(update={"id": "eval-dup-001"})

    ds1 = EvalDataset.model_validate(
        {
            "schemaVersion": "eval-dataset.v1",
            "datasetName": "test1",
            "version": "1.0.0",
            "description": "test",
            "items": [dup_item],
        }
    )
    ds2 = EvalDataset.model_validate(
        {
            "schemaVersion": "eval-dataset.v1",
            "datasetName": "test2",
            "version": "1.0.0",
            "description": "test",
            "items": [dup_item2],
        }
    )

    with pytest.raises(DatasetIntegrityError, match="Duplicate ID 'eval-dup-001'"):
        check_dataset_leakage_and_integrity({"test1": ds1, "test2": ds2})


def test_split_leakage_detector_catches_pii() -> None:
    bad_item = EvalItem(
        id="eval-bad-001",
        query="관리자 전화번호 010-1234-5678 로 연락해줘",
        answerable=True,
    )
    ds = EvalDataset.model_validate(
        {
            "schemaVersion": "eval-dataset.v1",
            "datasetName": "test_pii",
            "version": "1.0.0",
            "description": "test",
            "items": [bad_item],
        }
    )
    with pytest.raises(DatasetIntegrityError, match="PII or secret token detected"):
        check_dataset_leakage_and_integrity({"test_pii": ds})


def test_split_leakage_detector_catches_cross_split_leakage() -> None:
    leak_query = "가족과 함께 가기 좋은 한옥과 고즈넉한 전통 골목 코스 추천해줘"
    item1 = EvalItem(
        id="base-001",
        query=leak_query,
        answerable=True,
    )
    item2 = EvalItem(
        id="unans-001",
        query=leak_query,
        answerable=False,
    )
    ds_base = EvalDataset.model_validate(
        {
            "schemaVersion": "eval-dataset.v1",
            "datasetName": "baseline_labeled",
            "version": "1.0.0",
            "description": "test",
            "items": [item1],
        }
    )
    ds_unans = EvalDataset.model_validate(
        {
            "schemaVersion": "eval-dataset.v1",
            "datasetName": "unanswerable",
            "version": "1.0.0",
            "description": "test",
            "items": [item2],
        }
    )
    with pytest.raises(DatasetIntegrityError, match="Query leakage between answerable suites"):
        check_dataset_leakage_and_integrity(
            {"baseline_labeled": ds_base, "unanswerable": ds_unans}
        )
