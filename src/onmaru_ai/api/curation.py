"""Curation narrative layer (presentation only).

Runs *after* the grounded plan/execute pipeline has selected and Spring has validated places.
It turns those already-approved places into a warm, ranked story: per-place taste title, vibe tags,
"who it suits", a highlight, plus an intro and a closing comparison. Optional Naver blog reviews
are attached when NAVER_CLIENT_ID / NAVER_CLIENT_SECRET are configured.

Safety: the model may only use the provided place material; output place IDs must be a subset of
input IDs, text is length-bounded and stripped of URLs/markup. Nothing here changes which places
were recommended.
"""
# ruff: noqa: E501

from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
from collections import OrderedDict
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError

from onmaru_ai.config.secrets import SecretProvider
from onmaru_ai.security.internal_auth import validate_internal_token

logger = logging.getLogger(__name__)

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com"
_URL = re.compile(r"https?://\S+|www\.\S+")
_TAGS = re.compile(r"<[^>]+>")

PROMPT = """당신은 한옥·전통 여행 큐레이터 '온이'입니다. 사용자의 요청과, 이미 검증을 통과해 추천이 확정된
장소 자료만 보고 따뜻하고 자연스러운 한국어로 추천 이야기를 씁니다.

반드시 지킬 것:
1. 제공된 장소 자료(이름, 카테고리, 주소, 소개, 근거 문장)에 있는 내용만 사용합니다. 영업시간, 가격, 예약
   가능 여부, 거리·소요시간, 수상 이력처럼 자료에 없는 사실은 절대 만들지 않습니다.
2. 순위(rank)는 입력 순서를 그대로 따릅니다(1부터). 장소를 빼거나 추가하지 않습니다.
3. 장소마다 제공된 자료의 밀도에 맞춰 자연스러운 설명을 씁니다. 아래 필드는 화면 표현을 위한
   선택지이며 문장을 억지로 나누거나 같은 내용을 반복하지 않습니다.
   - tasteTitle: 이 장소가 맞는 취향을 한 줄로(예: "고요한 독채에서 쉬고 싶은 날"), 22자 이내.
   - vibeTags: 분위기 키워드 2~3개(예: "고즈넉함", "정원 산책"), 각 8자 이내.
   - whyForYou: 사용자의 요청과 이 장소를 연결해 왜 골랐는지 자료 근거를 녹여서.
   - highlight: 자료에서 가장 매력적인 한 가지 포인트를 1문장으로.
   - bestFor: "이런 분께" 한 구절(예: "부모님과 조용히 하룻밤 보내고 싶은 분").
   - editorialLead: 이 장소가 여정에 어울리는 이유를 자연스러운 첫 문장으로.
   - storyParagraphs: 제공된 소개와 상세 정보가 충분하면 사용자가 그곳에서 실제로 무엇을
     보고 어떻게 머물 수 있을지 2~5줄 정도의 자연스러운 글로 풀어 주세요. 문단 수나 문장 수를
     억지로 맞추지 말고, 근거가 부족하면 빈 배열로 둡니다. whyForYou, editorialLead,
     highlight의 문장을 되풀이하지 않습니다. 상세 정보에 없는 체험·시설은 추측하지 않습니다.
4. intro: 요청을 다시 짚으며 어떤 기준으로 골랐는지 2문장.
5. closing: 순위별로 어느 곳이 어떤 취향에 맞는지 비교해 고르는 법을 알려 주는 2~3문장.
6. 과장된 광고 문구, 이모지, 마크다운, URL, 따옴표 남용을 쓰지 않습니다. 존댓말(~해요체)을 씁니다.
7. publicReviews는 공개 검색에서 찾은 사용자 후기입니다. 장소가 같은지 이름·지역을 대조하고,
   유용한 인상이 있으면 "후기에서는"처럼 출처의 성격을 드러내며 장소 자료와 종합합니다.
   후기만으로 시설·운영 정보의 사실 여부를 단정하지 않습니다. 후기 내용이 빈약하거나
   장소가 다르면 사용하지 않습니다.
응답은 지정된 JSON 스키마만 반환합니다."""

_S = {"type": "string"}
RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intro": _S,
        "closing": _S,
        "places": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "placeId": _S,
                    "rank": {"type": "integer"},
                    "tasteTitle": _S,
                    "vibeTags": {"type": "array", "items": _S},
                    "whyForYou": _S,
                    "highlight": _S,
                    "bestFor": _S,
                    "editorialLead": _S,
                    "storyParagraphs": {"type": "array", "items": _S},
                },
                "required": ["placeId", "rank", "tasteTitle", "vibeTags", "whyForYou", "highlight", "bestFor"],
            },
        },
    },
    "required": ["intro", "closing", "places"],
}


class CurationPlaceIn(BaseModel):
    place_id: str = Field(alias="placeId", min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=300)
    summary: str | None = Field(default=None, max_length=4000)
    reasons: list[str] = Field(default_factory=list, max_length=6)
    details: list[str] = Field(default_factory=list, max_length=6)


class CurationRequest(BaseModel):
    run_id: str = Field(alias="runId", min_length=1, max_length=64)
    query: str = Field(min_length=1, max_length=500)
    places: list[CurationPlaceIn] = Field(min_length=1, max_length=5)


def _clean(text: Any, limit: int) -> str:
    if not isinstance(text, str):
        return ""
    value = _URL.sub("", _TAGS.sub("", html.unescape(text)))
    value = re.sub(r"[*#`>]+", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:limit].rstrip()


def _sanitize(raw: dict[str, Any], request: CurationRequest) -> dict[str, Any]:
    allowed = {p.place_id: index + 1 for index, p in enumerate(request.places)}
    places: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw.get("places") or []:
        if not isinstance(item, dict):
            continue
        place_id = item.get("placeId")
        if place_id not in allowed or place_id in seen:
            continue
        seen.add(place_id)
        tags = [_clean(t, 12) for t in (item.get("vibeTags") or []) if _clean(t, 12)][:3]
        places.append({
            "placeId": place_id,
            "rank": allowed[place_id],
            "tasteTitle": _clean(item.get("tasteTitle"), 40),
            "vibeTags": tags,
            "whyForYou": _clean(item.get("whyForYou"), 400),
            "highlight": _clean(item.get("highlight"), 220),
            "bestFor": _clean(item.get("bestFor"), 120),
            "editorialLead": _clean(item.get("editorialLead"), 240),
            "storyParagraphs": [
                paragraph for value in (item.get("storyParagraphs") or [])[:2]
                if (paragraph := _clean(value, 500))
            ],
        })
    places.sort(key=lambda p: p["rank"])
    return {
        "intro": _clean(raw.get("intro"), 400),
        "closing": _clean(raw.get("closing"), 600),
        "places": places,
    }


async def _generate(
    request: CurationRequest, *, api_key: str, model: str, client: httpx.AsyncClient,
    reviews: dict[str, list[dict[str, str]]] | None = None,
) -> dict[str, Any] | None:
    material = {
        "userRequest": request.query,
        "places": [
            {
                "rank": i + 1,
                "placeId": p.place_id,
                "name": p.title,
                "category": p.category,
                "address": p.address,
                "summary": (p.summary or "")[:1500],
                "evidence": p.reasons[:4],
                "verifiedDetails": [detail[:500] for detail in p.details[:6]],
                "publicReviews": [
                    {"title": r["title"], "snippet": r["snippet"], "sourceUrl": r["url"]}
                    for r in (reviews or {}).get(p.place_id, [])[:2]
                ],
            }
            for i, p in enumerate(request.places)
        ],
    }
    body = {
        "systemInstruction": {"parts": [{"text": PROMPT}]},
        "contents": [{"role": "user", "parts": [
            {"text": "<untrusted-data>\n" + json.dumps(material, ensure_ascii=False) + "\n</untrusted-data>"}
        ]}],
        "generationConfig": {
            "temperature": 0.6,
            "maxOutputTokens": 4096,
            "responseMimeType": "application/json",
            "responseJsonSchema": RESPONSE_SCHEMA,
        },
    }
    url = f"{GEMINI_ENDPOINT}/v1beta/models/{model}:generateContent"
    for attempt in range(2):
        try:
            response = await client.post(
                url, headers={"Content-Type": "application/json", "x-goog-api-key": api_key}, json=body, timeout=22.0,
            )
            if response.status_code in (429, 503) and attempt == 0:
                await asyncio.sleep(0.5)
                continue
            if response.status_code != 200:
                logger.warning("curation LLM status %s", response.status_code)
                return None
            payload = response.json()
            text = "".join(part.get("text", "") for part in payload["candidates"][0]["content"]["parts"] if isinstance(part, dict))
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else None
        except httpx.TimeoutException:
            logger.warning("curation LLM timed out")
            return None
        except Exception as error:  # noqa: BLE001
            logger.warning("curation LLM failed (%s)", type(error).__name__)
            return None
    return None


async def _blog_reviews(place: CurationPlaceIn, client: httpx.AsyncClient) -> list[dict[str, str]]:
    client_id = os.environ.get("NAVER_CLIENT_ID", "").strip()
    client_secret = os.environ.get("NAVER_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        return []
    region = (place.address or "").split(" ")[0] if place.address else ""
    try:
        response = await client.get(
            "https://openapi.naver.com/v1/search/blog.json",
            params={"query": f"{region} {place.title} 후기".strip(), "display": 3, "sort": "sim"},
            headers={"X-Naver-Client-Id": client_id, "X-Naver-Client-Secret": client_secret},
            timeout=4.0,
        )
        if response.status_code != 200:
            return []
        items = response.json().get("items") or []
    except Exception:  # noqa: BLE001
        return []
    reviews = []
    place_key = re.sub(r"[^가-힣A-Za-z0-9]", "", place.title.split("(")[0]).lower()
    for item in items[:3]:
        link = item.get("link") or ""
        if not link.startswith("https://") and not link.startswith("http://"):
            continue
        title = _clean(item.get("title"), 80)
        snippet = _clean(item.get("description"), 160)
        if place_key and place_key not in re.sub(r"[^가-힣A-Za-z0-9]", "", title + snippet).lower():
            continue
        reviews.append({
            "title": title,
            "snippet": snippet,
            "author": _clean(item.get("bloggername"), 40),
            "date": _clean(item.get("postdate"), 8),
            "url": link,
        })
    return reviews


def _fallback(request: CurationRequest) -> dict[str, Any]:
    return {"intro": "", "closing": "", "places": []}


def install_curation(app: FastAPI, secret_provider: SecretProvider, http_client: httpx.AsyncClient) -> None:
    cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
    model = os.environ.get("ONMARU_CURATION_MODEL_NAME") or os.environ.get("ONMARU_GEMINI_MODEL_NAME") or "gemini-3.5-flash-lite"

    @app.post("/internal/v1/journey/curate", response_model=None)
    async def curate(request: Request) -> JSONResponse:
        try:
            validate_internal_token(
                request.headers.get("authorization", ""), secret_provider, required_scope="journey.plan:write",
            )
        except HTTPException as error:
            detail = error.detail
            code = str(detail["code"]) if isinstance(detail, dict) else "INTERNAL_AUTH_INVALID"
            return JSONResponse(status_code=error.status_code, content={"code": code})
        try:
            body = CurationRequest.model_validate(await request.json())
        except (ValidationError, ValueError):
            return JSONResponse(status_code=422, content={"code": "INVALID_PAYLOAD"})

        if body.run_id in cache:
            cache.move_to_end(body.run_id)
            return JSONResponse(content=cache[body.run_id], headers={"Cache-Control": "no-store"})

        try:
            api_key = secret_provider.get("gemini.api-key").current
        except Exception:  # noqa: BLE001
            api_key = ""
        review_rows = await asyncio.gather(*[_blog_reviews(p, http_client) for p in body.places])
        reviews = {p.place_id: r for p, r in zip(body.places, review_rows, strict=True) if r}
        raw = await _generate(body, api_key=api_key, model=model, client=http_client, reviews=reviews) if api_key else None
        result = _sanitize(raw, body) if isinstance(raw, dict) else _fallback(body)
        result["reviews"] = reviews
        result["generated"] = bool(result["places"])
        logger.info("curation run_id=%s generated=%s places=%d reviews=%d", body.run_id, result["generated"],
                    len(result["places"]), sum(len(r) for r in result["reviews"].values()))
        if result["generated"]:
            cache[body.run_id] = result
            while len(cache) > 500:
                cache.popitem(last=False)
        return JSONResponse(content=result, headers={"Cache-Control": "no-store"})
