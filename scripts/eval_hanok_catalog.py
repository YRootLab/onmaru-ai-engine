"""Compare known anchor hits and nearby coverage on the backend's local catalog."""

import asyncio
import json
import sys
from pathlib import Path

import httpx

from onmaru_ai.api.catalog import Search, load_categories, search


async def evaluate(origin: str, fixture: Path) -> None:
    categories = load_categories(sys.argv[3])
    anchors = json.loads(fixture.read_text())[::2]
    regions = ["서울", "강릉", "경주", "제주", "인천", "전주", "서귀포"]
    async with httpx.AsyncClient(base_url=origin) as client:
        for region, anchor in zip(regions, anchors, strict=True):
            raw = await client.post(
                "/api/v1/planner/places/catalog/search",
                json={"category": "HANOK", "page": 1, "query": region},
            )
            raw.raise_for_status()
            baseline = [p["placeId"] for p in raw.json()["items"]][:3]
            current = await search(client, origin, Search(region=region), categories)
            ids = [p["placeId"] for p in current["items"]]
            nearby = {}
            for category in ("FOOD", "CAFE", "STAY"):
                body = Search.model_validate(
                    {
                        "nearby": {
                            "category": category,
                            "lat": anchor["lat"],
                            "lng": anchor["lng"],
                        }
                    }
                )
                result = await search(client, origin, body, categories)
                nearby[category] = [len(result["items"]), result["radiusM"]]
            print(
                region,
                anchor["anchor"],
                anchor["id"] in baseline,
                anchor["id"] in ids,
                [p["name"] for p in current["items"]],
                nearby,
            )


if __name__ == "__main__":
    asyncio.run(evaluate(sys.argv[1], Path(sys.argv[2])))
