"""Intent templates and v1-to-v2 plan adaptation (Issue #133 / Wave 8)."""

from __future__ import annotations

from onmaru_ai.contracts.models import ApprovedQueryPlan, PlanProposal, PlanStep


def create_similar_places_template(
    place_name: str,
    *,
    region_code: str | None = None,
    category_codes: tuple[str, ...] = (),
    limit: int = 5,
) -> tuple[PlanStep, ...]:
    """
    SIMILAR_PLACES intent template:
    1. resolve_place: Ground mention to catalog place
    2. similar_places: Search similar places using reference place embedding/concepts
    3. get_place_facts: Extract verified catalog & description facts
    """
    step1 = PlanStep(
        step_id="step-1",
        tool="resolve_place",
        arguments={"name": place_name, "region_code": region_code},
        depends_on=(),
        max_candidates=10,
    )
    step2 = PlanStep(
        step_id="step-2",
        tool="similar_places",
        arguments={
            "reference_place_id": "$step-1.place_id",
            "category_codes": list(category_codes),
            "region_codes": [region_code] if region_code else [],
            "limit": limit,
        },
        depends_on=("step-1",),
        max_candidates=min(limit * 2, 50),
    )
    step3 = PlanStep(
        step_id="step-3",
        tool="get_place_facts",
        arguments={"place_ids": "$step-2.place_ids"},
        depends_on=("step-2",),
        max_candidates=limit,
    )
    return (step1, step2, step3)


def create_itinerary_template(
    primary_query: str,
    *,
    primary_category: str | None = None,
    secondary_category: str | list[str] | tuple[str, ...] | None = None,
    region_code: str | None = None,
    radius_km: float = 5.0,
    primary_limit: int = 3,
    secondary_limit: int = 3,
) -> tuple[PlanStep, ...]:
    """
    ITINERARY intent template (e.g. '한옥 정취 + 시장 먹거리'):
    1. search_places: Retrieve primary anchor places
    2. nearby: Retrieve secondary places within radius bound of primary anchor
    3. get_place_facts: Retrieve verified facts for the combined course
    """
    sec_cats = (
        [secondary_category]
        if isinstance(secondary_category, str)
        else list(secondary_category or ())
    )
    step1 = PlanStep(
        step_id="step-1",
        tool="search_places",
        arguments={
            "query": primary_query,
            "category_codes": [primary_category] if primary_category else [],
            "region_codes": [region_code] if region_code else [],
            "limit": primary_limit,
        },
        depends_on=(),
        max_candidates=min(primary_limit * 2, 50),
    )
    step2 = PlanStep(
        step_id="step-2",
        tool="nearby",
        arguments={
            "reference_place_id": "$step-1.place_ids[0]",
            "category_codes": sec_cats,
            "region_codes": [region_code] if region_code else [],
            "radius_km": radius_km,
            "max_radius_km": 20.0,
            "limit": secondary_limit,
        },
        depends_on=("step-1",),
        max_candidates=min(secondary_limit * 2, 50),
    )
    step3 = PlanStep(
        step_id="step-3",
        tool="get_place_facts",
        arguments={"place_ids": "$step-1.place_ids + $step-2.place_ids"},
        depends_on=("step-1", "step-2"),
        max_candidates=primary_limit + secondary_limit,
    )
    return (step1, step2, step3)


def convert_v1_plan_to_v2_steps(plan: ApprovedQueryPlan | PlanProposal) -> tuple[PlanStep, ...]:
    """
    Interprets a v1 query plan as a single-step v2 plan for backward compatibility.
    Acceptance criterion: [ ] v1 계획이 v2 경로에서 그대로 동작한다
    """
    route = getattr(plan, "approved_route", getattr(plan, "route", "HYBRID"))
    mode = getattr(plan, "approved_retrieval_mode", getattr(plan, "retrieval_mode", "HYBRID"))
    query = plan.semantic_query or ""
    filters = getattr(plan, "approved_filters", getattr(plan, "proposed_filters", None))

    region_codes = list(filters.region_codes) if filters and filters.region_codes else []
    category_codes = list(filters.category_codes) if filters and filters.category_codes else []
    place_ids = list(filters.place_ids) if filters and filters.place_ids else []

    if route == "SQL_ONLY" and place_ids:
        return (
            PlanStep(
                step_id="step-1",
                tool="get_place_facts",
                arguments={"place_ids": place_ids},
                depends_on=(),
                max_candidates=30,
            ),
        )

    return (
        PlanStep(
            step_id="step-1",
            tool="search_places",
            arguments={
                "query": query,
                "retrieval_mode": mode,
                "region_codes": region_codes,
                "category_codes": category_codes,
                "limit": 10,
            },
            depends_on=(),
            max_candidates=30,
        ),
    )
