"""Opt-in catalog search. Results are discovery candidates, never approved plan IDs."""

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from onmaru_ai.config.secrets import SecretProvider
from onmaru_ai.security.internal_auth import validate_internal_token


class Nearby(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    category: Literal["FOOD", "CAFE", "STAY"]


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    region: str | None = Field(default=None, min_length=2, max_length=32)
    count: int = Field(default=3, ge=1, le=5)
    nearby: Nearby | None = None


class Place(BaseModel):
    placeId: str = Field(min_length=1)
    catalogRevisionId: str = Field(min_length=1)
    provider: str
    category: str
    name: str = Field(min_length=1)
    address: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    distanceM: int | None = Field(default=None, ge=0)


class Page(BaseModel):
    source: Literal["ONMARU"]
    items: list[Place] = Field(max_length=10)
    hasMore: bool


def load_categories(path: str | None) -> dict[tuple[str, str], str]:
    if not path:
        return {}
    rows = json.loads(Path(path).read_text(encoding="utf-8"))["items"]
    return {(row["placeId"], row["name"]): row["category"] for row in rows}


async def search(
    client: httpx.AsyncClient, origin: str, body: Search, categories: dict[tuple[str, str], str]
) -> dict[str, Any]:
    near = body.nearby
    if near and body.region:
        raise HTTPException(422, "Choose a region or nearby coordinates")
    category = near.category if near else "HANOK"
    found: dict[str, Place] = {}
    for radius in (500, 1000) if near else (0,):
        for page in range(1, 4):
            payload: dict[str, Any] = {"category": category, "page": page}
            if near:
                payload["scope"] = {
                    "type": "NEARBY",
                    "lat": near.lat,
                    "lng": near.lng,
                    "radiusM": radius,
                }
            else:
                payload["query"] = body.region or "한옥"
            response = await client.post(
                origin.rstrip("/") + "/api/v1/planner/places/catalog/search",
                json=payload,
                follow_redirects=False,
                timeout=2,
            )
            response.raise_for_status()
            result = Page.model_validate_json(response.content)
            for item in result.items:
                if item.category != category:
                    continue
                if near:
                    if item.distanceM is None or item.distanceM > radius:
                        continue
                else:
                    original = categories.get((item.placeId, item.name))
                    if item.provider not in {"ONMARU", "TOUR_API"}:
                        continue
                    if original not in {"HANOK", "HANOK_STAY"} and not re.search(
                        r"한옥|고택|가옥|종택|고가(?:$| )", item.name
                    ):
                        continue
                    if body.region and not any(
                        part.startswith(body.region) for part in item.address.split()[:2]
                    ):
                        continue
                found.setdefault(item.placeId, item)
            if not result.hasMore or (near and len(found) >= body.count):
                break
        if found:
            break
    items = list(found.values())
    if not near:
        # Prefer explicit names over generic lodging when the user asks for a landmark.
        items.sort(
            key=lambda p: (
                categories.get((p.placeId, p.name)) == "HANOK_STAY"
                and not re.search(r"한옥|고택|가옥|종택", p.name)
            )
        )
    items = items[: body.count]
    return {
        "items": [p.model_dump() for p in items],
        "requested": body.count,
        "missing": body.count - len(items),
        "radiusM": radius or None,
        "basis": "NEARBY_CATEGORY" if near else "CATALOG_SUBTYPE_OR_NAME",
    }


def install_catalog(
    app: FastAPI,
    secrets: SecretProvider,
    client: httpx.AsyncClient,
    origin: str,
    source_path: str | None = None,
) -> None:
    categories = load_categories(source_path)

    @app.post("/internal/v1/journey/catalog/search")
    async def catalog(body: Search, request: Request) -> dict[str, Any]:
        validate_internal_token(
            request.headers.get("authorization", ""), secrets, required_scope="journey.plan:write"
        )
        try:
            async with asyncio.timeout(5):
                return await search(client, origin, body, categories)
        except (httpx.HTTPError, TimeoutError, ValidationError) as exc:
            raise HTTPException(503, "CATALOG_UNAVAILABLE") from exc
