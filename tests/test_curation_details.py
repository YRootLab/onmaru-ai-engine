import asyncio
import json

import httpx

from onmaru_ai.api.curation import CurationRequest, _generate


def test_verified_place_details_reach_curation_model():
    captured = {}

    def respond(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": json.dumps({"intro": "", "closing": "", "places": []})}
                            ]
                        }
                    }
                ]
            },
        )

    body = CurationRequest.model_validate(
        {
            "runId": "test-run",
            "query": "서울 조용한 한옥",
            "places": [
                {
                    "placeId": "p-tourapi-1",
                    "title": "고택",
                    "summary": "한옥 소개",
                    "details": ["주차 불가", "안내 해설 제공"],
                }
            ],
        }
    )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await _generate(
                body,
                api_key="test",
                model="test-model",
                client=client,
                reviews={
                    "p-tourapi-1": [
                        {
                            "title": "고택 방문 후기",
                            "snippet": "마당이 조용했어요",
                            "url": "https://example.test/review",
                        }
                    ]
                },
            )

    asyncio.run(run())
    material = json.loads(captured["contents"][0]["parts"][0]["text"].split("\n")[1])
    assert material["places"][0]["verifiedDetails"] == ["주차 불가", "안내 해설 제공"]
    assert material["places"][0]["publicReviews"][0]["snippet"] == "마당이 조용했어요"
