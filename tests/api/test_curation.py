# ruff: noqa: E501
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from onmaru_ai.api.curation import PLACE_PROMPT, install_curation
from onmaru_ai.config.secrets import FakeSecretProvider
from onmaru_ai.security.internal_auth import create_internal_token

LONG_SUMMARY = "본채와 별채, 온돌룸, 정원으로 구성된 한옥스테이입니다. " * 80  # ~2,700 chars
LONG_PARAGRAPH = "정원과 대청을 사이에 두고 하루의 빛이 천천히 옮겨 갑니다. " * 40


def _token() -> str:
    now = datetime.now(UTC) - timedelta(seconds=10)
    return create_internal_token(
        secret="fake-internal-ai-service-token-current", issuer="onmaru-spring", subject="spring-api",
        audience="onmaru-ai", scope="journey.plan:write", jti="550e8400-e29b-41d4-a716-446655440000",
        issued_at=now, expires_at=now + timedelta(seconds=60),
    )


def _place_output(name: str) -> dict[str, Any]:
    return {
        "tasteTitle": "관광보다 머무는 시간 자체를 즐기고 싶다면",
        "vibeTags": ["고즈넉함", "정원 산책", "온돌", "넷째태그"],
        "whyForYou": f"{name}은 조용히 머물고 싶다는 질문에 맞춰 골랐어요.",
        "editorialLead": "본채와 별채가 정원을 감싸는 집이에요.",
        "storyParagraphs": [LONG_PARAGRAPH, "두 번째 문단이에요.", "세 번째 문단이에요.", "두 번째 문단이에요."],
        "narrative": "도착해 짐을 풀고 정원을 바라보다 보면 하루가 천천히 흘러가요.",
        "experienceMoments": ["온돌룸에서 한옥의 생활 방식 느껴보기", "정원에서 여유롭게 시간 보내기", "주방과 거실을 활용해 숙소 중심으로 계획하기"],
        "practicalTips": ["조용한 휴식이 중요하다면 실제 방문 후기에서 주변 소음과 공간의 독립성을 확인해 보세요."],
        "highlight": "정원을 품은 본채와 별채 구성이 매력이에요.",
        "bestFor": "부모님과 조용히 하룻밤 보내고 싶은 분",
        "nearbySuggestions": ["창덕궁", "북촌 한옥마을"],
        "keyPhrases": ["본채와 별채가 정원을 감싸는 집", "지어낸 구절이라 버려져야 함", "짧음"],
    }


def _gemini(payload: dict[str, Any], grounding: dict[str, Any] | None = None) -> httpx.Response:
    candidate: dict[str, Any] = {"content": {"parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}}
    if grounding:
        candidate["groundingMetadata"] = grounding
    return httpx.Response(200, json={"candidates": [candidate]})


class FakeGemini:
    def __init__(self, *, reject_grounding: bool = False, fail_place: str | None = None,
                 grounding: dict[str, Any] | None = None) -> None:
        self.requests: list[dict[str, Any]] = []
        self.reject_grounding = reject_grounding
        self.fail_place = fail_place
        self.grounding = grounding

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        if self.reject_grounding and "tools" in body:
            return httpx.Response(400, json={"error": "tools unsupported"})
        material = json.loads(body["contents"][0]["parts"][0]["text"].split("\n", 1)[1].rsplit("\n", 1)[0])
        if "place" not in material:
            return _gemini({"intro": "질문을 다시 짚어 볼게요. " * 60, "closing": "조건별로 고르는 법이에요. " * 60})
        name = material["place"]["name"]
        if name == self.fail_place:
            return httpx.Response(500)
        return _gemini(_place_output(name), self.grounding if "tools" in body else None)


def _body() -> dict[str, Any]:
    return {
        "runId": "run-196",
        "query": "서울에서 부모님과 조용히 머물 한옥",
        "places": [
            {"placeId": "p-1", "title": "앙니드 공이안", "category": "한옥스테이", "address": "서울 종로구 화동",
             "summary": LONG_SUMMARY, "reasons": ["정원", "온돌", "거실", "주방", "별채"]},
            {"placeId": "p-2", "title": "두번째 한옥", "category": "한옥스테이", "address": "서울 종로구 계동",
             "summary": "짧은 소개", "reasons": []},
        ],
    }


async def _post(fake: FakeGemini, body: dict[str, Any] | None = None) -> httpx.Response:
    app = FastAPI()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as upstream:
        install_curation(app, FakeSecretProvider(), upstream)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://ai") as client:
            return await client.post(
                "/internal/v1/journey/curate", json=body or _body(), headers={"Authorization": f"Bearer {_token()}"},
            )


def test_rich_fields_are_returned_without_truncation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ONMARU_CURATION_SEARCH_GROUNDING", raising=False)
    fake = FakeGemini()
    response = asyncio.run(_post(fake))

    assert response.status_code == 200
    data = response.json()
    assert data["generated"] is True
    assert len(data["intro"]) > 400 and len(data["closing"]) > 600
    first = data["places"][0]
    assert first["placeId"] == "p-1" and first["rank"] == 1
    # Keep whole paragraphs while limiting the total to five blocks.
    assert len(first["storyParagraphs"]) == 2
    assert len(first["storyParagraphs"][0]) > 1000
    assert first["narrative"]
    assert len(first["experienceMoments"]) == 3
    assert first["practicalTips"] and first["nearbySuggestions"] == ["창덕궁", "북촌 한옥마을"]
    assert len(first["vibeTags"]) == 3
    assert first["keyPhrases"] == ["본채와 별채가 정원을 감싸는 집"]
    assert "sources" not in first

    # Overview + one call per place, and the full summary/evidence reach the model (no 1,500-char cut).
    assert len(fake.requests) == 3
    place_materials = [r["contents"][0]["parts"][0]["text"] for r in fake.requests if '"place"' in r["contents"][0]["parts"][0]["text"]]
    assert any(LONG_SUMMARY.strip() in text for text in place_materials)
    assert any('"별채"' in text for text in place_materials)
    assert all("tools" not in r for r in fake.requests)


def test_prompt_allows_stable_knowledge_but_forbids_dynamic_facts() -> None:
    assert "널리 확립되어 바뀌지 않는 사실" in PLACE_PROMPT
    assert "영업시간" in PLACE_PROMPT and "단정하지 않습니다" in PLACE_PROMPT
    assert "전체 2~5문장" in PLACE_PROMPT


def test_search_grounding_attaches_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ONMARU_CURATION_SEARCH_GROUNDING", "true")
    grounding = {
        "groundingChunks": [
            {"web": {"uri": "https://example.org/a", "title": "공식 소개"}},
            {"web": {"uri": "https://example.org/a", "title": "중복"}},
            {"web": {"uri": "javascript:alert(1)", "title": "bad"}},
        ],
        "searchEntryPoint": {"renderedContent": "<div>suggestions</div>"},
    }
    fake = FakeGemini(grounding=grounding)
    data = asyncio.run(_post(fake)).json()

    place = data["places"][0]
    assert place["sources"] == [{"title": "공식 소개", "url": "https://example.org/a"}]
    assert place["searchEntryPoint"] == "<div>suggestions</div>"
    place_requests = [r for r in fake.requests if "tools" in r]
    assert len(place_requests) == 2  # only place calls research; the overview does not


def test_grounding_failure_falls_back_to_ungrounded_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ONMARU_CURATION_SEARCH_GROUNDING", "1")
    fake = FakeGemini(reject_grounding=True)
    data = asyncio.run(_post(fake)).json()

    assert data["generated"] is True and len(data["places"]) == 2
    assert all("sources" not in p for p in data["places"])


def test_one_failed_place_does_not_blank_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ONMARU_CURATION_SEARCH_GROUNDING", raising=False)
    data = asyncio.run(_post(FakeGemini(fail_place="앙니드 공이안"))).json()

    assert data["generated"] is True
    assert [p["placeId"] for p in data["places"]] == ["p-2"]
    assert data["places"][0]["rank"] == 2


def test_output_strips_urls_and_markup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ONMARU_CURATION_SEARCH_GROUNDING", raising=False)

    class Dirty(FakeGemini):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            if '"place"' not in body["contents"][0]["parts"][0]["text"]:
                return _gemini({"intro": "<b>안녕</b> https://evil.example", "closing": "**끝**"})
            out = _place_output("x")
            out["whyForYou"] = "자세히는 https://evil.example 를 보세요 <script>x</script>"
            return _gemini(out)

    data = asyncio.run(_post(Dirty())).json()
    assert data["intro"] == "안녕"
    assert data["closing"] == "끝"
    assert "http" not in data["places"][0]["whyForYou"] and "<" not in data["places"][0]["whyForYou"]


def _events(text: str) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


async def _stream(fake: FakeGemini, body: dict[str, Any] | None = None) -> tuple[httpx.Response, httpx.Response]:
    app = FastAPI()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as upstream:
        install_curation(app, FakeSecretProvider(), upstream)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://ai") as client:
            headers = {"Authorization": f"Bearer {_token()}"}
            first = await client.post("/internal/v1/journey/curate/stream", json=body or _body(), headers=headers)
            second = await client.post("/internal/v1/journey/curate/stream", json=body or _body(), headers=headers)
            return first, second


def test_stream_emits_reviews_before_ranked_places(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ONMARU_CURATION_SEARCH_GROUNDING", raising=False)
    fake = FakeGemini(fail_place="두번째 한옥")
    first, second = asyncio.run(_stream(fake))

    assert first.status_code == 200 and first.headers["content-type"].startswith("text/event-stream")
    events = _events(first.text)
    names = [name for name, _ in events]
    assert names.count("overview") == 1
    assert [data["placeId"] for name, data in events if name == "place" and data] == ["p-1"]
    assert names == ["overview", "reviews", "place", "done"]
    assert events[-1][1]["failedRanks"] == [2]
    assert events[-1][1]["status"] == "PARTIAL"

    # Second call replays from cache without calling the model again.
    calls = len(fake.requests)
    replay = _events(second.text)
    assert [name for name, _ in replay] == ["overview", "reviews", "place", "done"]
    assert len(fake.requests) == calls


def test_stream_requires_internal_token() -> None:
    app = FastAPI()

    async def run() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.MockTransport(FakeGemini())) as upstream:
            install_curation(app, FakeSecretProvider(), upstream)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://ai") as client:
                return await client.post("/internal/v1/journey/curate/stream", json=_body())

    assert asyncio.run(run()).status_code == 401


def test_partial_repair_across_sse_and_json(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="onmaru_ai.api.curation")
    from onmaru_ai.api import curation

    monkeypatch.setattr(curation, "_REPAIR_DELAY", 0)
    monkeypatch.delenv("ONMARU_CURATION_SEARCH_GROUNDING", raising=False)
    body = _body()
    body["places"] = [dict(body["places"][0], placeId=f"p-{i}", title=f"장소 {i}") for i in range(1, 6)]
    calls = [0] * 6

    def respond(request: httpx.Request) -> httpx.Response:
        text = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        material = json.loads(text.split("\n", 1)[1].rsplit("\n", 1)[0])
        rank = material.get("place", {}).get("rank", 0)
        calls[rank] += 1
        if rank in (1, 4) and calls[rank] <= 3:
            return httpx.Response(503)
        return FakeGemini()(request)

    async def run() -> None:
        app = FastAPI()
        async with AsyncClient(transport=httpx.MockTransport(respond)) as upstream:
            install_curation(app, FakeSecretProvider(), upstream)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://ai") as client:
                headers = {"Authorization": f"Bearer {_token()}"}
                route = "/internal/v1/journey/curate"
                events = _events((await client.post(route+"/stream", json=body, headers=headers)).text)
                assert [v["failedRanks"] for k, v in events if k == "done"] == [[1, 4]]
                assert calls == [1, 3, 1, 1, 3, 1]
                repaired, *responses = await asyncio.gather(
                    client.post(route+"/stream", json=body, headers=headers),
                    *(client.post(route, json=body, headers=headers) for _ in range(3)),
                )
                assert [v["rank"] for k, v in _events(repaired.text) if k == "place"] == [1, 2, 3, 4, 5]
                for response in responses:
                    assert response.json()["status"] == "COMPLETE"
                    assert [p["rank"] for p in response.json()["places"]] == [1, 2, 3, 4, 5]
                assert calls == [1, 4, 1, 1, 4, 1]
                assert "provider_calls=10 recovered=0" in caplog.text
                assert "provider_calls=2 recovered=2" in caplog.text
                assert body["query"] not in caplog.text

    asyncio.run(run())


def test_permanent_error_never_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    class Denied(FakeGemini):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            self.requests.append(json.loads(request.content))
            return httpx.Response(403)

    monkeypatch.setenv("ONMARU_CURATION_SEARCH_GROUNDING", "true")
    fake = Denied()
    first, second = asyncio.run(_stream(fake))
    for response in (first, second):
        done = _events(response.text)[-1][1]
        assert done["status"] == "FAILED" and done["retryableRanks"] == []
    assert len(fake.requests) == 3


def test_persistent_failure_has_bounded_recovery(monkeypatch: pytest.MonkeyPatch) -> None:
    from onmaru_ai.api import curation

    monkeypatch.setattr(curation, "_REPAIR_DELAY", 0)
    monkeypatch.delenv("ONMARU_CURATION_SEARCH_GROUNDING", raising=False)
    fake = FakeGemini(fail_place="두번째 한옥")

    async def run() -> None:
        app = FastAPI()
        async with AsyncClient(transport=httpx.MockTransport(fake)) as upstream:
            install_curation(app, FakeSecretProvider(), upstream)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://ai") as client:
                for expected in ([2], [2], [], []):
                    result = await client.post("/internal/v1/journey/curate", json=_body(),
                                               headers={"Authorization": f"Bearer {_token()}"})
                    assert result.json()["retryableRanks"] == expected
                    assert result.json()["failedRanks"] == [2]
                assert len(fake.requests) == 11  # overview + first place + three rounds of three attempts

    asyncio.run(run())


def test_duplicate_place_ids_rejected_before_generation() -> None:
    body = _body()
    body["places"][1] = body["places"][0]
    fake = FakeGemini()
    assert asyncio.run(_post(fake, body)).status_code == 422
    assert not fake.requests


def test_catalog_requires_auth_and_separates_hanok_from_nearby() -> None:
    from onmaru_ai.api.catalog import install_catalog

    calls = []

    def upstream(req: httpx.Request) -> httpx.Response:
        assert "authorization" not in req.headers
        data = json.loads(req.content)
        calls.append(data)
        row = dict(placeId="a", catalogRevisionId="v", provider="ONMARU", category="HANOK",
                   address="서울특별시 종로구", name="북촌한옥마을", lat=37.5, lng=127)
        items = [row, row, dict(row, name="서울상가", placeId="b"),
                 dict(row, address="강원도 강릉시", placeId="c")]
        if "scope" in data:
            items = [] if data["scope"]["radiusM"] == 500 else [
                dict(row, category="FOOD", provider="SEMAS", distanceM=650),
                dict(row, category="FOOD", placeId="x", distanceM=1050),
            ]
        return httpx.Response(200, json={"source": "ONMARU", "items": items, "hasMore": False})

    async def scenario() -> None:
        app = FastAPI()
        async with AsyncClient(transport=httpx.MockTransport(upstream)) as backend:
            install_catalog(app, FakeSecretProvider(), backend, "http://catalog")
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://ai") as client:
                url = "/internal/v1/journey/catalog/search"
                assert (await client.post(url, json={})).status_code == 401
                assert not calls
                client.headers["Authorization"] = f"Bearer {_token()}"
                response = await client.post(url, json={"region": "서울", "count": 4})
                assert response.json()["missing"] == 3
                assert [p["placeId"] for p in response.json()["items"]] == ["a"]
                response = await client.post(url, json={"nearby": {"category": "FOOD", "lat": 37.5, "lng": 127}})
                assert response.json()["radiusM"] == 1000
                assert len(response.json()["items"]) == 1

    asyncio.run(scenario())


def test_walk_overview_discloses_unconfirmed_conditions_and_shortfall() -> None:
    body = _body()
    body["query"] = "비오는날 조용한 한옥 산책 서울 4곳"
    response = asyncio.run(_post(FakeGemini(), body))
    assert response.status_code == 200
    intro = response.json()["intro"]
    assert "4곳 중 한옥 후보 2곳" in intro
    assert "비를 피할" in intro and "실시간 혼잡도" in intro

def test_ranked_stream_when_second_place_finishes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    from onmaru_ai.api import curation

    second = asyncio.Event()
    completed: list[int] = []

    async def reverse(request: Any, place: Any, rank: int, **kwargs: Any) -> dict[str, Any]:
        if rank == 1:
            await asyncio.wait_for(second.wait(), 2)
        completed.append(rank)
        second.set()
        return {"rank": rank, "placeId": place.place_id}

    monkeypatch.setattr(curation, "_curate_place", reverse)
    fresh, replay = asyncio.run(_stream(FakeGemini()))
    assert completed == [2, 1]
    for response in (fresh, replay):
        events = _events(response.text)
        assert [name for name, _ in events] == ["overview", "reviews", "place", "place", "done"]
        assert [data["rank"] for name, data in events if name == "place"] == [1, 2]


def test_five_seoul_places_keep_verified_details_and_distinct_copy() -> None:
    from onmaru_ai.api.curation import CurationPlaceIn, _sanitize_place

    body = _body()
    names = ["북촌한옥마을", "은평한옥마을", "남산골한옥마을", "백인제가옥", "김춘영가옥"]
    body.update(query="서울 한옥 산책", places=[
        {"placeId": f"p-{i}", "title": name, "details": [f"{name} 자료", "<b>해설</b>", "해설"]}
        for i, name in enumerate(names)
    ])
    fake = FakeGemini()
    result = asyncio.run(_post(fake, body)).json()
    assert len(result["places"]) == 5
    for request in fake.requests:
        text = request["contents"][0]["parts"][0]["text"]
        material = json.loads(text.split("\n", 1)[1].rsplit("\n", 1)[0])
        for row in material.get("places", [material.get("place")]):
            assert row["details"] == [row["name"] + " 자료", "해설"]
    place = CurationPlaceIn.model_validate(body["places"][0])
    raw = {"whyForYou": "골목 산책", "editorialLead": "골목 산책.",
           "storyParagraphs": ["골목 산책!", "한옥 거리", "한옥 거리."], "narrative": "한옥 거리!"}
    clean = _sanitize_place(raw, place, 1)
    assert clean and clean["storyParagraphs"] == ["한옥 거리"]
    assert not clean["editorialLead"] and not clean["narrative"]


def test_first_place_streams_before_slow_tail(monkeypatch: pytest.MonkeyPatch) -> None:
    from onmaru_ai.api import curation

    sent = asyncio.Event()
    encode = curation._sse

    async def generate(request: Any, place: Any, rank: int, **kwargs: Any) -> dict[str, Any]:
        if rank == 2:
            await asyncio.wait_for(sent.wait(), 1)
        return {"rank": rank, "placeId": place.place_id}

    def record(event: str, data: dict[str, Any]) -> str:
        if event == "place" and data["rank"] == 1:
            sent.set()
        return encode(event, data)

    monkeypatch.setattr(curation, "_curate_place", generate)
    monkeypatch.setattr(curation, "_sse", record)
    fresh, replay = asyncio.run(_stream(FakeGemini()))
    assert fresh.text == replay.text
    assert [name for name, _ in _events(fresh.text)] == ["overview", "reviews", "place", "place", "done"]


def test_address_only_prompt_requests_brief_copy_without_truncating_evidence() -> None:
    body = _body()
    body["places"][1].update(summary=body["places"][1]["address"])
    fake = FakeGemini()
    asyncio.run(_post(fake, body))
    prompts = [r["systemInstruction"]["parts"][0]["text"] for r in fake.requests]
    assert sum("장소명과 주소만으로" in p for p in prompts) == 1
    assert PLACE_PROMPT in prompts


def test_rate_limit_defers_repair_without_retry_storm() -> None:
    class Limited(FakeGemini):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            self.requests.append(json.loads(request.content))
            return httpx.Response(429, headers={"Retry-After": "1"})

    fake = Limited()
    fresh, replay = asyncio.run(_stream(fake))
    assert len(fake.requests) == 3
    assert fresh.text == replay.text
    assert _events(fresh.text)[-1][1]["retryableRanks"] == [1, 2]


def test_token_usage_aggregates_only_provider_metadata(caplog: pytest.LogCaptureFixture) -> None:
    class Metered(FakeGemini):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            data = super().__call__(request).json()
            data["usageMetadata"] = {"promptTokenCount": 10, "candidatesTokenCount": 3,
                                     "thoughtsTokenCount": 2, "totalTokenCount": 15}
            return httpx.Response(200, json=data)

    with caplog.at_level("INFO", logger="onmaru_ai.api.curation"):
        asyncio.run(_stream(Metered()))
    assert caplog.text.count("metered_calls=3 input_tokens=30 output_tokens=9 total_tokens=45") == 1
    assert _body()["query"] not in caplog.text
