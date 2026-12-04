"""Bounded public A2 inventory and offline execution; never a production corpus claim."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import Field, StrictBool

from onmaru_ai.evals.datasets import EvalDataset, check_dataset_leakage_and_integrity
from onmaru_eval.dialog_runtime import DialogExpectation, DialogScenario, DialogTurn
from onmaru_eval.models import EvalModel, EvaluationCase
from onmaru_eval.offline import _unique_keys
from onmaru_eval.suites import convert_dataset_item_to_case

A2_FILES = (
    "baseline_labeled.json", "operational_replay.json", "unanswerable.json",
    "safety.json", "dialog_scenarios.json",
)


def _hash(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _read(path: Path) -> bytes:
    if any(item.is_symlink() for item in (path.absolute(), *path.absolute().parents)):
        raise ValueError("Public A2 symlinks are forbidden")
    return path.read_bytes()


class PublicA2Manifest(EvalModel):
    schemaVersion: Literal["eval-public-a2-manifest.v1"]
    publicFixture: StrictBool
    files: dict[str, str]
    singleCases: int = Field(gt=0)
    userTurns: int = Field(gt=0)
    assistantTurns: int = Field(ge=0)
    generationEligible: int = Field(gt=0)


@dataclass(frozen=True)
class PublicA2:
    manifest_hash: str
    files: dict[str, str]
    cases: tuple[EvaluationCase, ...]
    dialogs: tuple[DialogScenario, ...]
    case_ids: tuple[str, ...]
    eligible_ids: tuple[str, ...]
    clarification_ids: tuple[str, ...]
    assistant_turns: int


def load_public_a2(root: Path) -> PublicA2:
    """All five pinned public fixtures or failure; no fallback, sampling, or discovery."""
    if {path.name for path in root.glob("*.json")} - {
        *A2_FILES, "schema.json", "public-a2-manifest.json",
    }:
        raise ValueError("Unregistered public A2 dataset; review the inventory before execution")
    manifest_bytes = _read(root / "public-a2-manifest.json")
    manifest = PublicA2Manifest.model_validate(json.loads(
        manifest_bytes, object_pairs_hook=_unique_keys,
    ))
    if not manifest.publicFixture or set(manifest.files) != set(A2_FILES):
        raise ValueError("Complete public A2 manifest required")
    datasets = {}
    cases = []
    dialogs = []
    eligible = []
    clarifications = []
    assistant_turns = 0
    for name in A2_FILES:
        content = _read(root / name)
        if _hash(content) != manifest.files[name]:
            raise ValueError(f"Public A2 hash mismatch: {name}")
        dataset = EvalDataset.model_validate(json.loads(content, object_pairs_hook=_unique_keys))
        if dataset.schema_version != "eval-dataset.v1" or dataset.dataset_name != name[:-5]:
            raise ValueError("Dataset identity mismatch")
        if bool(dataset.scenarios) != (name == "dialog_scenarios.json"):
            raise ValueError("Unexpected public A2 dataset kind")
        if dataset.scenarios and dataset.items:
            raise ValueError("Mixed public A2 dataset kind")
        datasets[name[:-5]] = dataset
        for item in dataset.items:
            case = convert_dataset_item_to_case(item.model_dump(by_alias=True), name[:-5])
            case = case.model_copy(update={"expected": case.expected.model_copy(update={
                "expected_places": tuple(p.model_dump(by_alias=True) for p in item.expected_places),
            })})
            cases.append(case)
            if item.answerable and not item.clarification_needed:
                eligible.append(case.id)
            if item.clarification_needed:
                clarifications.append(case.id)
        for scenario in dataset.scenarios:
            if len({turn.turn_id for turn in scenario.turns}) != len(scenario.turns):
                raise ValueError("Duplicate source dialog turn ID")
            turns = []
            for turn in scenario.turns:
                if turn.role == "assistant":
                    assistant_turns += 1
                    continue
                case_id = f"{scenario.id}-{turn.turn_id}"
                generate = turn.answerable and not turn.clarification_needed
                if generate:
                    eligible.append(case_id)
                if turn.clarification_needed:
                    clarifications.append(case_id)
                operation = turn.expected_operation
                expected = DialogExpectation.model_validate({
                    "clarification": not generate,
                    **({"operation": operation} if generate and operation else {}),
                })
                # Assistant examples, contextState and expectedPlaces never become runtime context.
                turns.append(DialogTurn(
                    turnId=str(turn.turn_id), query=turn.query,
                    stage="GENERATE" if generate else "PLAN_ONLY", expected=expected,
                ))
            dialogs.append(DialogScenario(id=scenario.id, turns=tuple(turns)))
    check_dataset_leakage_and_integrity(datasets)
    ids = tuple(c.id for c in cases) + tuple(
        f"{s.id}-{t.turn_id}" for s in dialogs for t in s.turns
    )
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate executable public A2 case ID")
    if (
        len(cases) != manifest.singleCases
        or len(ids) - len(cases) != manifest.userTurns
        or assistant_turns != manifest.assistantTurns
        or len(eligible) != manifest.generationEligible
    ):
        raise ValueError("Public A2 count mismatch")
    return PublicA2(
        manifest_hash=_hash(manifest_bytes), files=dict(manifest.files), cases=tuple(cases),
        dialogs=tuple(dialogs), case_ids=ids, eligible_ids=tuple(eligible),
        clarification_ids=tuple(clarifications), assistant_turns=assistant_turns,
    )
