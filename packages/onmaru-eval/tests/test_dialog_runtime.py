import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from onmaru_eval.runners.e2e import E2ERunner


@pytest.fixture(autouse=True)
def forbid_http(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Dialog evaluation must not dispatch HTTP")

    monkeypatch.setattr(httpx.Client, "send", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)


@contextmanager
def offline_runtime() -> Iterator[E2ERunner]:
    from onmaru_eval.llm.recorder import LLMRecorder
    from onmaru_eval.llm.transport import CassetteGeminiTransport

    from onmaru_ai.generation import GenerationInput

    root = Path(__file__).resolve().parents[1] / "fixtures/offline"
    data = GenerationInput.model_validate(
        json.loads((root / "runtime.json").read_text())["inputs"]["public-generation"]
    )
    yield E2ERunner(
        request_versions=data.current_versions,
        generation_input_loader=lambda case, approved: data,
        transport=CassetteGeminiTransport(LLMRecorder(root / "cassette.json")),
    )


def test_expected_mismatch_does_not_change_execution_or_confirmed_context() -> None:
    from onmaru_eval.dialog_runtime import DialogScenario, RuntimeDialogRunner

    payload: dict[str, Any] = {
        "id": "actual",
        "turns": [
            {"query": "조용한 한옥 추천"},
            {"query": "조용한 한옥 추천"},
        ],
    }
    baseline = RuntimeDialogRunner(offline_runtime).run(DialogScenario.model_validate(payload))
    payload["turns"][0]["expected"] = {"targets": ["fixture-answer"]}
    poisoned = RuntimeDialogRunner(offline_runtime).run(DialogScenario.model_validate(payload))
    assert baseline.passed
    assert not poisoned.passed
    assert len(baseline.turns) == len(poisoned.turns) == 2
    assert baseline.context == poisoned.context
    assert baseline.grounded_generation_turns == poisoned.grounded_generation_turns == 2


@pytest.mark.parametrize(
    "extra",
    [
        {"role": "assistant"},
        {"contextState": {"lastResults": ["fixture"]}},
        {"assistant": "fixture answer"},
    ],
)
def test_dialog_inputs_reject_answer_or_context_injection(extra: dict[str, object]) -> None:
    from onmaru_eval.dialog_runtime import DialogTurn

    with pytest.raises(ValueError):
        DialogTurn.model_validate({"query": "한적한 장소 추천", **extra})


def test_turn_bound_fails_before_opening_runtime() -> None:
    from onmaru_eval.dialog_runtime import DialogScenario, RuntimeDialogRunner

    factory = Mock(side_effect=AssertionError("Must not open a snapshot"))
    scenario = DialogScenario.model_validate({
        "id": "bounded", "turns": [{"query": "한적한 장소 추천"}] * 3,
    })
    report = RuntimeDialogRunner(factory, max_turns=2).run(scenario)
    assert report.exit_code == 1 and report.error == "TURN_LIMIT"
    assert report.generation_turns == 0
    factory.assert_not_called()


def test_clarification_bound_does_not_fake_production_rounds() -> None:
    from onmaru_eval.dialog_runtime import DialogScenario, RuntimeDialogRunner

    scenario = DialogScenario.model_validate({"id": "clarify", "turns": [
        {"query": "세 번째 곳 설명", "stage": "PLAN_ONLY"},
        {"query": "세 번째 곳 설명", "stage": "PLAN_ONLY"},
    ]})
    report = RuntimeDialogRunner(offline_runtime, max_clarifications=1).run(scenario)
    assert report.exit_code == 1 and report.error == "CLARIFICATION_LIMIT"
    assert report.plan_only_turns == 2 and report.grounded_generation_turns == 0
    assert all(turn.observed["clarification"]["round"] == 1 for turn in report.turns)
    assert not report.context.last_results and report.context.loop == 2


def test_failed_runtime_close_does_not_commit_confirmed_places() -> None:
    from onmaru_eval.dialog_runtime import DialogScenario, RuntimeDialogRunner

    @contextmanager
    def failing_close() -> Iterator[E2ERunner]:
        with offline_runtime() as runtime:
            yield runtime
        raise RuntimeError("isolated runtime close failed")

    report = RuntimeDialogRunner(failing_close).run(DialogScenario.model_validate({
        "id": "failed-close", "turns": [{"query": "조용한 한옥 추천"}],
    }))
    assert report.exit_code == 1
    assert not report.context.last_results and not report.context.shown_place_ids
    assert report.grounded_generation_turns == 0


def test_turn_bound_fails_before_opening_any_runtime() -> None:
    from unittest.mock import Mock

    from onmaru_eval.dialog_runtime import DialogScenario, RuntimeDialogRunner

    factory = Mock()
    report = RuntimeDialogRunner(factory, max_turns=1).run(
        DialogScenario.model_validate(
            {
                "id": "bounded",
                "turns": [{"query": "추천"}, {"query": "추천"}],
            }
        )
    )
    assert report.error == "TURN_LIMIT" and report.exit_code == 1
    factory.assert_not_called()


def test_clarification_bound_is_eval_safety_not_production_round() -> None:
    from onmaru_eval.dialog_runtime import DialogScenario, RuntimeDialogRunner

    report = RuntimeDialogRunner(offline_runtime, max_clarifications=1).run(
        DialogScenario.model_validate(
            {
                "id": "clarify",
                "turns": [
                    {"query": "세 번째 곳 설명", "stage": "PLAN_ONLY"},
                    {"query": "세 번째 곳 설명", "stage": "PLAN_ONLY"},
                ],
            }
        ),
    )
    assert report.error == "CLARIFICATION_LIMIT" and report.exit_code == 1
    assert report.generation_turns == report.grounded_generation_turns == 0
    assert report.outcome == "ERROR" and not report.context.last_results
    assert [t.observed["clarification"]["round"] for t in report.turns] == [1, 1]


def test_plan_only_success_is_not_a_generated_dialog() -> None:
    from onmaru_eval.dialog_runtime import DialogScenario, RuntimeDialogRunner

    report = RuntimeDialogRunner(offline_runtime).run(
        DialogScenario.model_validate(
            {
                "id": "planned",
                "turns": [{"query": "한적한 장소 추천", "stage": "PLAN_ONLY"}],
            }
        )
    )
    assert report.passed and report.outcome == "PLAN_ONLY"
    assert report.plan_only_turns == 1 and report.grounded_generation_turns == 0
    assert not report.context.last_results and not report.context.shown_place_ids
