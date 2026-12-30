import asyncio
import json

import httpx
from fastapi import FastAPI

from onmaru_ai.api.curation import install_curation
from onmaru_ai.config.secrets import FakeSecretProvider
from tests.api.test_curation import _body, _gemini, _place_output, _token


def test_english_and_korean_same_board_use_separate_generation_and_cache() -> None:
    prompts: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        prompt = payload["systemInstruction"]["parts"][0]["text"]
        prompts.append(prompt)
        english = "ALL narrative fields" in prompt
        material = json.loads(
            payload["contents"][0]["parts"][0]["text"]
            .split("<untrusted-data>")[1]
            .split("</untrusted-data>")[0]
        )
        if "places" in material:
            return _gemini(
                {"intro": "A peaceful hanok trip." if english else "한옥 여행", "closing": ""}
            )
        result = _place_output("place")
        result["whyForYou"] = "A garden offers room to pause." if english else "정원에서 쉬어요."
        return _gemini(result)

    async def run() -> None:
        app = FastAPI()
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as upstream:
            install_curation(app, FakeSecretProvider(), upstream)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://ai"
            ) as client:
                body = _body()
                headers = {"Authorization": "Bearer " + _token()}
                ko = await client.post("/internal/v1/journey/curate", json=body, headers=headers)
                en = await client.post(
                    "/internal/v1/journey/curate", json=dict(body, locale="en"), headers=headers
                )
                assert ko.json()["contentLanguage"] == "ko"
                assert en.json()["contentLanguage"] == "en"
                assert en.json()["intro"] == "A peaceful hanok trip."
                assert en.json()["places"][0]["placeId"] == body["places"][0]["placeId"]
                assert en.json()["places"][0]["whyForYou"] == "A garden offers room to pause."
                assert len(prompts) == 6

    asyncio.run(run())
