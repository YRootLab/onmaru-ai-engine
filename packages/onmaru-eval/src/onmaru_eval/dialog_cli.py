"""Closed dialog CLI adapters. Python harness injection is never selected by strings/env."""

import argparse
import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, StrictBool, model_validator

from onmaru_ai.contracts import ApprovedQueryPlan, Versions
from onmaru_ai.generation import GenerationInput
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_eval.dialog_runtime import DialogScenario, RuntimeDialogRunner
from onmaru_eval.llm.recorder import LLMRecorder
from onmaru_eval.llm.transport import CassetteGeminiTransport
from onmaru_eval.models import EvalModel, EvaluationCase
from onmaru_eval.offline import _unique_keys
from onmaru_eval.runners.e2e import E2ERunner


class PublicDialogs(EvalModel):
    schemaVersion: Literal["eval-public-dialog.v1"]
    publicFixture: StrictBool
    cases: tuple[DialogScenario, ...] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def unique_ids(self) -> "PublicDialogs":
        ids = [case.id for case in self.cases]
        keys = []
        for case in self.cases:
            for turn in case.turns:
                if turn.turn_id is None:
                    raise ValueError("CLI turns require explicit turnId")
                keys.append(f"{case.id}-{turn.turn_id}")
        if len(ids) != len(set(ids)) or len(keys) != len(set(keys)):
            raise ValueError("Duplicate case or global turn ID")
        return self


class OfflineDialogConfig(EvalModel):
    schemaVersion: Literal["eval-offline-dialog.v1"]
    publicFixture: StrictBool
    cassette: str
    requestVersions: Versions
    catalog: tuple[CatalogEntry, ...]
    inputs: dict[str, GenerationInput]


@dataclass(frozen=True)
class DialogRuntimeHook:
    """Explicit Python-only capability from the trusted disposable harness."""

    factory: Callable[[], AbstractContextManager[E2ERunner]]
    catalog: tuple[CatalogEntry, ...] = ()

    def __post_init__(self) -> None:
        if (
            not callable(self.factory)
            or not isinstance(self.catalog, tuple)
            or any(not isinstance(item, CatalogEntry) for item in self.catalog)
        ):
            raise ValueError("Typed Python harness capability required")


def _read(path: Path) -> Any:
    if path.is_symlink():
        raise ValueError("Input symlinks are forbidden")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)


def _offline(path: Path, cases: PublicDialogs) -> DialogRuntimeHook:
    config = OfflineDialogConfig.model_validate(_read(path))
    if not config.publicFixture:
        raise ValueError("Only public fixtures are supported")
    root = path.resolve().parent
    relative = Path(config.cassette)
    cassette = (root / relative).resolve()
    if relative.is_absolute() or ".." in relative.parts or not cassette.is_relative_to(root):
        raise ValueError("Cassette path escapes the public configuration")
    current = root
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise ValueError("Cassette symlinks are forbidden")
    if not cassette.is_file():
        raise ValueError("Missing public cassette")
    ids = {
        f"{case.id}-{turn.turn_id}"
        for case in cases.cases
        for turn in case.turns
        if turn.stage == "GENERATE"
    }
    if set(config.inputs) != ids:
        raise ValueError("Missing or unused generation inputs")
    if any(data.current_versions != config.requestVersions for data in config.inputs.values()):
        raise ValueError("Configured versions differ")

    def load(case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
        data = config.inputs[case.id]
        if data.approved_plan != approved:
            raise ValueError("Materialized input differs from actual approval")
        return data

    @contextmanager
    def factory() -> Iterator[E2ERunner]:
        recorder = LLMRecorder(cassette, mode="PLAYBACK_ONLY")
        yield E2ERunner(
            catalog=config.catalog,
            request_versions=config.requestVersions,
            generation_input_loader=load,
            recorder=recorder,
            transport=CassetteGeminiTransport(recorder),
        )

    return DialogRuntimeHook(factory, config.catalog)


def dialog_command(args: argparse.Namespace, hook: DialogRuntimeHook | None = None) -> int:
    body: dict[str, Any] = {"schemaVersion": "eval-dialog-report.v1", "passed": False}
    try:
        cases = PublicDialogs.model_validate(_read(Path(args.scenario)))
        if not cases.publicFixture:
            raise ValueError("Only public scenarios are supported")
        if hook is not None and (not isinstance(hook, DialogRuntimeHook) or args.offline_runtime):
            raise ValueError("Select one typed runtime boundary")
        backend = "PYTHON_HARNESS" if hook is not None else "PUBLIC_OFFLINE"
        if hook is None:
            if not args.offline_runtime:
                raise ValueError("Public offline configuration is required")
            hook = _offline(Path(args.offline_runtime), cases)
        runner = RuntimeDialogRunner(
            hook.factory,
            catalog=hook.catalog,
            max_turns=args.max_turns,
            max_clarifications=args.max_clarifications,
        )
        reports = []
        for case in cases.cases:
            report = runner.run(case)
            data = report.model_dump(mode="json")
            # Behavioral normalization only: existing run metrics/timing observations are untouched.
            for turn in data["turns"]:
                turn["observed"].pop("latencyMs", None)
            reports.append({"caseId": case.id, **data})
        body.update(backend=backend, cases=reports, passed=all(item["passed"] for item in reports))
    except Exception as exc:
        body["error"] = f"DIALOG_CONFIGURATION_ERROR:{type(exc).__name__}"
    encoded = json.dumps(body, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    return 0 if body["passed"] else 1
