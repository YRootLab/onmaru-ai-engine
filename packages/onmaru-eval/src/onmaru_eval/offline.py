"""Closed public-fixture configuration; never provisions a live provider."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import StrictBool

from onmaru_ai.contracts import ApprovedQueryPlan
from onmaru_ai.generation import GenerationInput
from onmaru_eval.llm.recorder import LLMRecorder
from onmaru_eval.llm.transport import CassetteGeminiTransport
from onmaru_eval.models import EvalModel, EvaluationCase
from onmaru_eval.runners.e2e import E2ERunner


class OfflineRuntime(EvalModel):
    schemaVersion: Literal["eval-offline-runtime.v1"]
    publicFixture: StrictBool
    cassette: str
    inputs: dict[str, GenerationInput]


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate configuration key")
        result[key] = value
    return result


def offline_runner(path: Path, cases: Sequence[EvaluationCase]) -> E2ERunner:
    config = OfflineRuntime.model_validate(json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys,
    ))
    if not config.publicFixture:
        raise ValueError("Only reviewed public fixtures are supported")
    ids = [case.id for case in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate evaluation case IDs")
    if set(config.inputs) - set(ids):
        raise ValueError("Configuration references unknown case IDs")
    if any(case.is_answerable and case.id not in config.inputs for case in cases):
        raise ValueError("Answerable case has no configured input")
    root = path.resolve().parent
    cassette = (root / config.cassette).resolve()
    if Path(config.cassette).is_absolute() or not cassette.is_relative_to(root):
        raise ValueError("Cassette must be relative to configuration directory")
    if not cassette.is_file():
        raise FileNotFoundError("Offline cassette is missing")

    def load(case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
        data = config.inputs[case.id]
        if data.approved_plan != approved:
            raise ValueError("Configured approval differs from actual planner approval")
        return data

    return E2ERunner(generation_input_loader=load, transport=CassetteGeminiTransport(
        LLMRecorder(cassette, mode="PLAYBACK_ONLY"),
    ))
