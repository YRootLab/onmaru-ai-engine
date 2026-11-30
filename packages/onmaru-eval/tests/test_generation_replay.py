"""Synthetic public fixtures traverse the real provider and grounding validators."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from onmaru_eval.llm.recorder import LLMRecorder
from onmaru_eval.llm.transport import CassetteGeminiTransport
from onmaru_eval.models import CaseExpected, EvaluationCase
from onmaru_eval.runners.e2e import E2ERunner

from onmaru_ai.contracts import ApprovedQueryPlan, validate_approval
from onmaru_ai.generation import EvidenceGenerator, GenerationInput
from onmaru_ai.observability import InMemoryTelemetrySink
from onmaru_ai.providers.gemini.adapter import GeminiAdapter
from onmaru_ai.providers.gemini.models import (
    GeminiConfig,
    GeminiPricing,
    GeminiTransportRequest,
    GeminiTransportResponse,
)

FIXTURES = Path(__file__).resolve().parents[3] / "tests/generation/fixtures"


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


class SyntheticTransport:
    def __init__(self, output: object, *, error: Exception | None = None) -> None:
        self.output = output
        self.error = error
        self.calls = 0

    async def generate(self, request: GeminiTransportRequest) -> GeminiTransportResponse:
        self.calls += 1
        assert request.timeout_seconds == 1
        if self.error is not None:
            raise self.error
        return GeminiTransportResponse(200, {
            "candidates": [{"content": {"parts": [{"text": json.dumps(self.output)}]}}],
        }, {"x-secret": "DO_NOT_RECORD"})

    async def stream(
        self, request: GeminiTransportRequest,
    ) -> AsyncIterator[GeminiTransportResponse]:
        raise AssertionError("No streaming in grounded generation")
        yield


def execute(transport: CassetteGeminiTransport, data: Any = None) -> Any:
    provider = GeminiAdapter(
        GeminiConfig("eval", "gemini-2.5-flash", 2048, GeminiPricing(0, 0)),
        transport, api_key="SYNTHETIC_CREDENTIAL_DO_NOT_RECORD",
        telemetry_sink=InMemoryTelemetrySink(),
    )
    return asyncio.run(EvidenceGenerator(provider).generate(
        GenerationInput.model_validate(data if data is not None else fixture("input")),
        timeout_seconds=1,
    ))


@pytest.mark.parametrize("output,expected", [
    ("valid-output", None), ("extra-field", "INVALID_OUTPUT"),
    ("unknown-fact", "INVALID_OUTPUT"), ("outside-evidence", "INVALID_OUTPUT"),
])
def test_real_generation_record_and_replay(
    tmp_path: Path, output: str, expected: str | None,
) -> None:
    path = tmp_path / "cassette.json"
    live = SyntheticTransport(fixture(output))
    writer = LLMRecorder(path, mode="RECORD_UPDATE")
    recorded = execute(CassetteGeminiTransport(writer, live=live, public_fixture=True))
    assert recorded.fallback == expected
    assert live.calls == 1
    player = CassetteGeminiTransport(LLMRecorder(path), live=live)
    replayed = execute(player)
    assert replayed == recorded
    assert live.calls == 1
    stored = path.read_text()
    assert "SYNTHETIC_CREDENTIAL_DO_NOT_RECORD" not in stored
    assert "DO_NOT_RECORD" not in stored


def test_playback_miss_never_dispatches(tmp_path: Path) -> None:
    live = SyntheticTransport(fixture("valid-output"))
    with pytest.raises(KeyError):
        execute(CassetteGeminiTransport(LLMRecorder(tmp_path / "absent.json"), live=live))
    assert live.calls == 0


def test_invalid_evidence_rejected_before_provider(tmp_path: Path) -> None:
    live = SyntheticTransport(fixture("valid-output"))
    data = fixture("input")
    data["documents"][0]["text"] = "different public synthetic evidence"
    transport = CassetteGeminiTransport(LLMRecorder(tmp_path / "absent.json"), live=live)
    result = execute(transport, data)
    assert result.fallback == "INVALID_EVIDENCE"
    assert live.calls == 0


@pytest.mark.parametrize("change", ["prompt", "model", "schema"])
def test_actual_wire_changes_invalidate_playback(tmp_path: Path, change: str) -> None:
    path = tmp_path / "cassette.json"
    live = SyntheticTransport({})
    request = GeminiTransportRequest("https://example.test/gemini-2.5-flash", {}, {
        "prompt": "public fixture", "schema": {"type": "object"},
    }, 1)
    writer = CassetteGeminiTransport(
        LLMRecorder(path, mode="RECORD_UPDATE"), live=live, public_fixture=True,
    )
    asyncio.run(writer.generate(request))
    body = dict(request.body)
    url = request.url
    if change == "model":
        url += "-changed"
    else:
        body[change] = "changed"
    changed = GeminiTransportRequest(url, {}, body, 1)
    with pytest.raises(KeyError):
        asyncio.run(CassetteGeminiTransport(LLMRecorder(path), live=live).generate(changed))
    assert live.calls == 1


def test_recording_requires_public_fixture_opt_in(tmp_path: Path) -> None:
    live = SyntheticTransport(fixture("valid-output"))
    with pytest.raises(PermissionError):
        execute(CassetteGeminiTransport(LLMRecorder(
            tmp_path / "cassette.json", mode="RECORD_UPDATE",
        ), live=live))
    assert live.calls == 0


def test_production_timeout_fallback_is_not_retried_or_recorded(tmp_path: Path) -> None:
    path = tmp_path / "cassette.json"
    live = SyntheticTransport({}, error=TimeoutError("synthetic timeout"))
    result = execute(CassetteGeminiTransport(
        LLMRecorder(path, mode="RECORD_UPDATE"), live=live, public_fixture=True,
    ))
    assert result.fallback == "PROVIDER_TIMEOUT"
    assert live.calls == 1
    assert not path.exists()


@pytest.mark.parametrize("url", [
    "https://user:credential@example.test/model",
    "https://example.test/model?key=credential",
    "https://example.test/model#credential",
])
def test_credential_urls_rejected_before_recording(tmp_path: Path, url: str) -> None:
    path = tmp_path / "cassette.json"
    live = SyntheticTransport({})
    transport = CassetteGeminiTransport(
        LLMRecorder(path, mode="RECORD_UPDATE"), live=live, public_fixture=True,
    )
    with pytest.raises(ValueError, match="credential-free"):
        asyncio.run(transport.generate(GeminiTransportRequest(url, {}, {}, 1)))
    assert live.calls == 0
    assert not path.exists()


def generation_input(case: EvaluationCase, plan: ApprovedQueryPlan) -> GenerationInput:
    data = fixture("input")
    data["approvedPlan"] = plan.model_dump(mode="json", by_alias=True)
    data["evidenceSet"]["planHash"] = plan.approved_plan_hash
    data["evidenceSet"]["versions"] = data["approvedPlan"]["versions"]
    data["currentVersions"] = data["approvedPlan"]["versions"]
    return GenerationInput.model_validate(data)


def runtime_case() -> EvaluationCase:
    return EvaluationCase(id="public-generation", query="조용한 한옥 추천",
                          expected=CaseExpected(), isAnswerable=True)


def test_e2e_real_generation_record_and_playback(tmp_path: Path) -> None:
    path = tmp_path / "e2e.json"
    live = SyntheticTransport(fixture("valid-output"))
    record = E2ERunner(generation_input_loader=generation_input,
        transport=CassetteGeminiTransport(LLMRecorder(path, mode="RECORD_UPDATE"),
                                          live=live, public_fixture=True))
    result = record.run_case(runtime_case())
    assert result.passed
    assert result.observed["grounded"] is True
    assert result.observed["proposal"]["places"][0]["placeId"] == "place-1"
    replay = E2ERunner(generation_input_loader=generation_input,
        transport=CassetteGeminiTransport(LLMRecorder(path), live=live))
    replayed = replay.run_case(runtime_case())
    assert replayed.passed
    assert replayed.observed["proposal"] == result.observed["proposal"]
    assert live.calls == 1


@pytest.mark.parametrize("failure", ["missing-loader", "missing-cassette", "bad-evidence",
                                     "provider-failure", "wrong-plan"])
def test_e2e_runtime_failures_are_not_grounded(tmp_path: Path, failure: str) -> None:
    live = SyntheticTransport({}, error=TimeoutError("synthetic"))
    path = tmp_path / "e2e.json"

    def loader(case: EvaluationCase, plan: ApprovedQueryPlan) -> GenerationInput:
        data = generation_input(case, plan)
        if failure == "bad-evidence":
            return data.model_copy(update={"documents": ()})
        if failure == "wrong-plan":
            return GenerationInput.model_validate(fixture("input"))
        return data

    recorder = LLMRecorder(path, mode=(
        "RECORD_UPDATE" if failure == "provider-failure" else "PLAYBACK_ONLY"))
    runner = E2ERunner(
        generation_input_loader=None if failure == "missing-loader" else loader,
        transport=CassetteGeminiTransport(recorder, live=live, public_fixture=True),
    )
    result = runner.run_case(runtime_case())
    assert not result.passed
    assert result.outcome == "ERROR"
    assert result.observed["grounded"] is False
    assert live.calls == (1 if failure == "provider-failure" else 0)


def test_e2e_empty_generated_places_is_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace

    live = SyntheticTransport(fixture("valid-output"))
    runner = E2ERunner(generation_input_loader=generation_input,
        transport=CassetteGeminiTransport(
            LLMRecorder(tmp_path / "empty.json", mode="RECORD_UPDATE"),
            live=live, public_fixture=True))
    original = runner._generator.generate

    async def empty(*args: Any, **kwargs: Any) -> Any:
        result = await original(*args, **kwargs)
        return replace(result, proposal=result.proposal.model_copy(update={"places": ()}))

    monkeypatch.setattr(runner._generator, "generate", empty)
    result = runner.run_case(runtime_case())
    assert not result.passed
    assert result.outcome == "ERROR"
    assert result.observed["grounded"] is False
    assert result.observed["proposal"] is None


def test_e2e_post_generation_exception_clears_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    class InvalidProposal:
        @property
        def places(self) -> Any:
            raise ValueError("synthetic post-generation validation failure")

    async def generate(*args: Any, **kwargs: Any) -> Any:
        return SimpleNamespace(fallback=None, proposal=InvalidProposal())

    live = SyntheticTransport({})
    runner = E2ERunner(generation_input_loader=generation_input,
        transport=CassetteGeminiTransport(LLMRecorder(tmp_path / "none.json"), live=live))
    monkeypatch.setattr(runner._generator, "generate", generate)
    result = runner.run_case(runtime_case())
    assert not result.passed
    assert result.observed["grounded"] is False
    assert result.observed["proposal"] is None
    assert live.calls == 0


def test_e2e_conflicting_approved_constraints_block_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from onmaru_eval.runners import e2e

    original = validate_approval

    def corrupt_after_validation(*args: Any, **kwargs: Any) -> None:
        original(*args, **kwargs)
        # Fault injection at the approval boundary tests the runner's independent
        # pre-generation constraint gate, rather than depending on planner policy.
        approved = args[2]
        object.__setattr__(approved.approved_filters, "place_ids", ("place-1",))
        object.__setattr__(approved.approved_filters, "excluded_place_ids", ("place-1",))

    monkeypatch.setattr(e2e, "validate_approval", corrupt_after_validation)
    live = SyntheticTransport({})

    def loader(*args: Any) -> GenerationInput:
        pytest.fail("Constraint violation must be blocked before loader invocation")

    runner = E2ERunner(generation_input_loader=loader,
        transport=CassetteGeminiTransport(LLMRecorder(tmp_path / "none.json"), live=live))
    result = runner.run_case(runtime_case())
    assert not result.passed
    assert result.observed["grounded"] is False
    assert result.observed["constraintViolated"] is True
    assert live.calls == 0
