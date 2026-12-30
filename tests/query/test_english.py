from tests.query.test_planner import planner, request


def test_english_request_retains_entity_and_concept_constraints() -> None:
    plan = planner().plan(request("Recommend quiet hanoks in Seoul"))
    assert plan.route == "HYBRID"
    assert plan.proposed_filters.region_codes == ("SEOUL",)
    assert set(plan.retrieval_expression.positive_concept_codes) == {"QUIET", "HANOK"}
    assert plan.semantic_query == "Recommend quiet hanoks in Seoul"

def test_english_negation_is_not_turned_into_a_positive_condition() -> None:
    plan = planner().plan(request("Recommend hanoks in Seoul without traditional markets"))
    assert "TRADITIONAL_MARKET" in plan.retrieval_expression.negative_concept_codes
    assert "TRADITIONAL_MARKET" not in plan.retrieval_expression.positive_concept_codes

