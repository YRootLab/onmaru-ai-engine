"""Public A2 coverage must never shrink to the supported/replayed subset."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from onmaru_ai.evals.datasets import DatasetIntegrityError

ROOT = Path(__file__).resolve().parents[3]


def test_public_a2_inventory_counts_every_user_case_and_preserves_labels() -> None:
    from onmaru_eval.whole_corpus import load_public_a2

    corpus = load_public_a2(ROOT / "evals/datasets")
    assert len(corpus.cases) == 180
    assert len(corpus.dialogs) == 10
    assert len(corpus.case_ids) == 200
    assert len(corpus.eligible_ids) == 146
    assert len(corpus.clarification_ids) == 4
    assert corpus.assistant_turns == 20
    assert corpus.cases[0].expected.expected_places[0]["placeId"] == "p-tourapi-1105980"
    assert corpus.dialogs[0].turns[1].turn_id == "3"
    assert corpus.dialogs[0].turns[1].query.startswith("북촌한옥마을은 좋은데")
    assert corpus.files["baseline_labeled.json"] == "sha256:" + hashlib.sha256(
        (ROOT / "evals/datasets/baseline_labeled.json").read_bytes(),
    ).hexdigest()


@pytest.mark.parametrize("fault", [
    "missing", "empty", "changed", "symlink", "manifest", "ancestor-symlink",
    "duplicate-key", "duplicate-id", "empty-repinned", "count", "private", "extra-dataset",
    "duplicate-turn",
])
def test_public_a2_inventory_rejects_missing_or_changed_input(tmp_path: Path, fault: str) -> None:
    from onmaru_eval.whole_corpus import load_public_a2

    shutil.copytree(ROOT / "evals/datasets", tmp_path / "datasets")
    root = tmp_path / "datasets"
    source = root / "operational_replay.json"
    if fault == "missing":
        source.unlink()
    elif fault == "empty":
        source.write_text('{"items": []}')
    elif fault == "changed":
        source.write_bytes(source.read_bytes() + b"\n")
    elif fault == "symlink":
        source.unlink()
        source.symlink_to(ROOT / "evals/datasets/operational_replay.json")
    elif fault == "ancestor-symlink":
        (tmp_path / "link").symlink_to(tmp_path, target_is_directory=True)
        root = tmp_path / "link/datasets"
    elif fault == "extra-dataset":
        shutil.copyfile(source, root / "new_active.json")
    elif fault in {"duplicate-id", "empty-repinned", "duplicate-turn"}:
        if fault == "duplicate-turn":
            source = root / "dialog_scenarios.json"
        raw = json.loads(source.read_text())
        if fault == "duplicate-turn":
            raw["scenarios"][0]["turns"][1]["turnId"] = 1
        else:
            raw["items"] = [] if fault == "empty-repinned" else [raw["items"][0]] * 30
        source.write_text(json.dumps(raw))
        pin = root / "public-a2-manifest.json"
        raw = json.loads(pin.read_text())
        raw["files"][source.name] = "sha256:" + hashlib.sha256(source.read_bytes()).hexdigest()
        pin.write_text(json.dumps(raw))
    else:
        pin = root / "public-a2-manifest.json"
        raw = json.loads(pin.read_text())
        if fault == "count":
            raw["generationEligible"] = 145
        elif fault == "private":
            raw["publicFixture"] = False
        elif fault == "duplicate-key":
            pin.write_text(pin.read_text().replace('"singleCases": 180',
                                                 '"singleCases": 180, "singleCases": 180'))
        else:
            del raw["files"]["operational_replay.json"]
        if fault != "duplicate-key":
            pin.write_text(json.dumps(raw))
    with pytest.raises((ValueError, OSError, DatasetIntegrityError)):
        load_public_a2(root)


def test_public_corpus_command_requires_a_typed_snapshot_runtime(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    from onmaru_eval.cli import main

    output = tmp_path / "report.json"
    output.write_text('{"exitCode": 0}')
    assert main([
        "corpus", "--datasets", str(ROOT / "evals/datasets"), "--output", str(output),
    ]) == 1
    assert "snapshot runtime" in capsys.readouterr().err
    assert not output.exists()


def test_standalone_generation_can_require_the_recommendation_operation() -> None:
    from onmaru_eval.models import CaseExpected, EvaluationCase
    from onmaru_eval.runners.e2e import E2ERunner

    from onmaru_ai.query.dictionary import CatalogEntry

    runner = E2ERunner(catalog=(CatalogEntry(
        code="p-tourapi-bukchon", kind="PLACE", display_label="북촌 한옥마을",
    ),))
    result = runner.run_case(EvaluationCase(
        id="unsupported-explain", query="북촌 한옥마을 설명", expected=CaseExpected(),
    ), recommendation_only=True)
    assert result.observed["questionFrame"]["operation"] == "EXPLAIN"
    assert result.observed["generationError"] == "UNSUPPORTED_OPERATION"
    assert not result.passed and not result.observed["grounded"]


def test_corpus_output_cannot_remove_a_dataset(tmp_path: Path) -> None:
    from onmaru_eval.cli import main

    shutil.copytree(ROOT / "evals/datasets", tmp_path / "datasets")
    source = tmp_path / "datasets/operational_replay.json"
    original = source.read_bytes()
    assert main([
        "corpus", "--datasets", str(source.parent), "--output", str(source),
    ]) == 1
    assert source.read_bytes() == original


def test_corpus_os_command_fails_without_harness(tmp_path: Path) -> None:
    import subprocess
    import sys

    output = tmp_path / "report.json"
    result = subprocess.run([
        sys.executable, "-m", "onmaru_eval.cli", "corpus",
        "--datasets", str(ROOT / "evals/datasets"), "--output", str(output),
    ], capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "snapshot runtime" in result.stderr
    assert not output.exists()
