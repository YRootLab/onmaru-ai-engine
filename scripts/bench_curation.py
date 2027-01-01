"""Run with uv run python scripts/bench_curation.py in a repository checkout."""
import asyncio
import statistics
import sys
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

from onmaru_ai.api import curation


async def measure() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests/api"))
    import test_curation as fixture

    first, total = [], []
    original = curation._sse

    async def place(request: Any, item: Any, rank: int, **kwargs: Any) -> dict[str, Any]:
        await asyncio.sleep(0.02 if rank == 1 else 0.12)
        return {"placeId": item.place_id, "rank": rank}

    def record(event: str, data: Any) -> str:
        elapsed = (time.perf_counter() - start) * 1000
        if event == "place" and data["rank"] == 1 and len(first) == i:
            first.append(elapsed)
        if event == "done" and len(total) == i:
            total.append(elapsed)
        return original(event, data)

    with patch.object(curation, "_curate_place", place), patch.object(curation, "_sse", record), \
            patch.object(curation, "_blog_reviews", return_value=[]):
        for i in range(30):
            start = time.perf_counter()
            response, replay = await fixture._stream(fixture.FakeGemini())
            assert response.text == replay.text
            assert len(first) == len(total) == i + 1
    for name, samples in (("first", first), ("done", total)):
        print(name, "ms p50", round(statistics.median(samples), 2),
              "p95", round(sorted(samples)[28], 2))


if __name__ == "__main__":
    asyncio.run(measure())
