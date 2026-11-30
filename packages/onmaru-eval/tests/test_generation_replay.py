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
