"""Run from repository root with PYTHONPATH pointing at the target revision's src."""
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

from onmaru_ai.composition import DEFAULT_CATALOG_ENTRIES
from onmaru_ai.query import CatalogEntry, QueryPlanner
from onmaru_ai.retrieval import hybrid

rows = json.loads(Path(sys.argv[1]).read_text())["items"]
catalog = DEFAULT_CATALOG_ENTRIES + tuple(
    CatalogEntry(code=r["placeId"], kind="PLACE", display_label=r["name"]) for r in rows
)
request = runpy.run_path("tests/query/test_planner.py")["request"]
planner = QueryPlanner(catalog=catalog)
for query in (
    "비오는날 조용한 한옥 산책하고싶어 서울쪽이면 좋아.",
    "비 오는 날 서울에서 조용히 산책할 한옥 4곳 추천해 줘",
    "서울 한옥 카페 4곳",
):
    proposal = planner.plan(request(query))
    filters = proposal.proposed_filters
    plan = SimpleNamespace(approved_filters=filters, semantic_query=proposal.semantic_query)
    categories = (
        hybrid._search_categories(plan) if hasattr(hybrid, "_search_categories")
        else hybrid._expand_category_codes(filters.category_codes)
    )
    walk = hasattr(hybrid, "_hanok_walk") and hybrid._hanok_walk(plan)
    regions = {code.upper() for code in filters.region_codes or ()}
    matches = []
    for row in rows:
        region = "KR-11" if (row["address"] or "").startswith("서울") else ""
        if regions and region not in regions:
            continue
        if categories and row["category"] not in categories:
            continue
        if walk and not hybrid._walk_destination(row["name"], row["category"], region, regions):
            continue
        matches.append(row)
    print(json.dumps({
        "query": query, "region": sorted(regions), "categories": categories,
        "eligible": len(matches),
        "seoul": sum((r["address"] or "").startswith("서울") for r in matches),
        "villages": [r["name"] for r in matches if r["name"] in (
            "북촌한옥마을", "남산골한옥마을", "은평한옥마을"
        )],
    }, ensure_ascii=False))
