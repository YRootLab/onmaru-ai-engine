"""Evaluation-only unary cassette transport beneath the production Gemini adapter.

Use only reviewed public/synthetic fixture requests and responses for recording.
Provider timeout, parsing, telemetry and grounding validation stay in production code.
No request headers or request text are persisted. Only retry-after response
headers are retained to preserve rate-limit semantics.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from urllib.parse import urlsplit

from onmaru_ai.providers.gemini.models import GeminiTransportRequest, GeminiTransportResponse
from onmaru_ai.providers.gemini.transport import GeminiTransport
from onmaru_eval.llm.recorder import LLMRecorder


class CassetteGeminiTransport:
    def __init__(
        self, recorder: LLMRecorder, *, live: GeminiTransport | None = None,
        public_fixture: bool = False,
    ) -> None:
        self.recorder = recorder
        self.live = live
        self.public_fixture = public_fixture

    async def generate(self, request: GeminiTransportRequest) -> GeminiTransportResponse:
        url = urlsplit(request.url)
        if (
            url.scheme != "https" or not url.hostname or url.username is not None
            or url.password is not None or url.query or url.fragment
        ):
            raise ValueError("Cassette transport requires a credential-free HTTPS URL")
        # URL includes the actual configured model; body includes policy, prompt,
        # generation parameters and actual response schema, not caller labels.
        key_input = {"url": request.url, "body": request.body}
        key_args = ("gemini-wire.v1", request.url, "gemini-response.v1", key_input)
        if self.recorder.mode != "RECORD_UPDATE":
            cached = self.recorder.get_response(*key_args)
            if cached is not None:
                return GeminiTransportResponse(
                    cached["status"], cached["body"], cached.get("headers", {}),
                )
        if self.live is None or not self.public_fixture:
            raise PermissionError(
                "Recording requires injected transport and reviewed public fixtures",
            )
        response = await self.live.generate(request)
        self.recorder.record_response(*key_args, {
            "status": response.status_code, "body": response.body,
            "headers": {k: v for k, v in response.headers.items() if k.lower() == "retry-after"},
        })
        self.recorder.save()
        return response

    async def stream(
        self, request: GeminiTransportRequest,
    ) -> AsyncIterator[GeminiTransportResponse]:
        raise RuntimeError("Evaluation cassettes support unary grounded generation only")
        yield  # pragma: no cover
