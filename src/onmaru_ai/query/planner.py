"""Pure plan proposal builder. Retrieval and all model calls belong to approved execution."""
from __future__ import annotations

from onmaru_ai.contracts import (
    ContextTransition,
    ContractViolation,
    FailureReasonCode,
    PlanProposal,
    SafeQueryRequest,
    StepSummary,
    StepSummaryVersions,
    compute_plan_hash,
    validate_plan,
)
from onmaru_ai.contracts.models import Clarification, RetrievalMode, Route
from onmaru_ai.contracts.vocabulary import CLARIFICATION_QUESTIONS, PlanReasonCode

from ..retrieval.probe import CandidateProbe
from .clarify import ClarificationManager
from .dictionary import DICTIONARY_VERSION, EXACT_CONCEPTS, CatalogEntry
from .interpretation import Interpretation, InterpretationError, interpret
from .llm_parser import LLMQueryParser
from .policy import policy_reason
from .references import ReferenceResolver


def retrieval_mode(frame: Interpretation, has_preferences: bool = False) -> RetrievalMode:
    if frame.is_partial:
        if not frame.positive and not frame.targets and not frame.negative and not frame.fields:
            return "DENSE_ONLY"
        return "HYBRID"
    if frame.has_negation or frame.operation in ("COMPARE", "REFINE"):
        return "HYBRID"
    if not frame.negative and len(frame.targets) + len(frame.positive) == 1:
        if frame.targets or set(frame.positive) <= EXACT_CONCEPTS:
            if has_preferences:
                # BM25-only is removed when preferences exist; always use HYBRID
                return "HYBRID"
            return "LEXICAL_ONLY"
        return "DENSE_ONLY"
    return "HYBRID"


class QueryPlanner:
    """Uses a reviewed local catalog. Has no network, provider, or executor capability."""

    def __init__(
        self,
        *,
        catalog: tuple[CatalogEntry, ...] = (),
        llm_parser: LLMQueryParser | None = None,
        probe: CandidateProbe | None = None,
        clarification_manager: ClarificationManager | None = None,
        reference_resolver: ReferenceResolver | None = None,
        enable_clarification_loop: bool = False,
    ) -> None:
        self._catalog = catalog
        self._llm_parser = llm_parser or LLMQueryParser(catalog=catalog)
        self._probe = probe or CandidateProbe(catalog=catalog)
        self._clarification_mgr = clarification_manager or ClarificationManager()
        self._reference_resolver = reference_resolver or ReferenceResolver(catalog=catalog)
        self._enable_clarification_loop = enable_clarification_loop

    def plan(self, request: SafeQueryRequest) -> PlanProposal:
        if request.versions.question_dictionary_version != DICTIONARY_VERSION:
            raise ContractViolation("VERSION_MISMATCH")

        denied = policy_reason(request.safe_query)
        if denied is not None:
            return self._clarify(request, InterpretationError(denied))

        # Apply multi-turn context and reference resolution if conversation_context is present
        ref_match = None
        if request.conversation_context is not None:
            try:
                ref_match = self._reference_resolver.resolve(
                    request.safe_query, request.conversation_context
                )
                request = self._reference_resolver.apply_context_to_request(request)
            except InterpretationError as error:
                return self._clarify(request, error)

        # Parse with LLM parser (runs in shadow mode or active mode)
        llm_result = self._llm_parser.parse(request)

        try:
            frame = interpret(request, self._catalog)
        except InterpretationError as error:
            return self._clarify(request, error)

        # Apply resolved reference targets if frame has no explicit targets
        if ref_match is not None and ref_match.target_place_ids and not frame.targets:
            new_targets = ref_match.target_place_ids
            new_op = (
                "COMPARE"
                if ref_match.ref_type == "COMPARE"
                else (
                    "EXPLAIN"
                    if ref_match.ref_type in ("DIRECT", "ORDINAL")
                    else frame.operation
                )
            )
            frame = Interpretation(
                frame.text,
                new_op,
                new_targets,
                frame.positive,
                frame.negative,
                frame.fields,
                frame.filters.model_copy(
                    update={
                        "pinned_place_ids": new_targets,
                    }
                ),
                True,
                frame.has_negation,
                is_partial=False,
            )

        # Clarification loop for broad / underspecified queries
        is_vague_query = (
            llm_result.raw_slots.clarification_needed
            or (
                self._enable_clarification_loop
                and not frame.targets
                and not frame.filters.region_codes
                and not frame.filters.category_codes
                and not frame.positive
            )
        )
        if is_vague_query and not frame.targets:
            probe_result = self._probe.probe(
                request,
                where_terms=llm_result.raw_slots.where,
                what_terms=llm_result.raw_slots.what,
            )
            is_specific = bool(
                frame.targets
                or (frame.filters.region_codes and frame.filters.category_codes)
            )
            sufficiency = self._clarification_mgr.evaluate_sufficiency(
                llm_result.raw_slots,
                probe_result,
                round_number=1,
                is_specific_query=is_specific,
            )
            if not sufficiency.is_sufficient and sufficiency.chosen_slot:
                clarification = self._clarification_mgr.create_clarification(
                    sufficiency.chosen_slot,
                    llm_result.raw_slots,
                    probe_result,
                    query_text=request.safe_query,
                    round_number=1,
                )
                return self._clarify(
                    request,
                    InterpretationError("AMBIGUOUS_TARGET"),
                    clarification_model=clarification,
                )

        has_preferences = bool(
            llm_result.raw_slots.vibe
            or llm_result.raw_slots.who
            or llm_result.raw_slots.purpose
        )
        mode = (
            retrieval_mode(frame, has_preferences=has_preferences)
            if frame.has_body
            else "NONE"
        )
        route: Route
        reason: PlanReasonCode
        if mode == "NONE":
            route, reason = "SQL_ONLY", PlanReasonCode.CANONICAL_FACT_ONLY
        elif frame.fields:
            route, reason = "SQL_PLUS_RETRIEVAL", PlanReasonCode.CANONICAL_FACT_WITH_RETRIEVAL
        else:
            route = mode
            reason = {"LEXICAL_ONLY": PlanReasonCode.EXACT_PUBLIC_TERM,
                      "DENSE_ONLY": PlanReasonCode.SINGLE_SEMANTIC_TOPIC,
                      "HYBRID": PlanReasonCode.COMPOSITE_QUERY}[mode]
        filled_slots = tuple(sorted({str(c) for c in frame.positive + tuple(frame.fields)}))
        interpretation_status = "PARTIAL" if frame.is_partial else "SUCCESS"
        summary = StepSummary(
            interpretation_status=interpretation_status,
            filled_slots=filled_slots,
            llm_used=not llm_result.is_fallback,
            llm_fallback=llm_result.is_fallback,
            decision="ANSWER",
            decision_reason=str(reason),
            versions=StepSummaryVersions(
                corpus_revision=request.versions.corpus_revision,
                prompt_version=self._llm_parser.config.prompt_version,
            ),
        )

        proposed_filters = frame.filters
        if not self._llm_parser.config.shadow_mode and not llm_result.is_fallback:
            proposed_filters = llm_result.frame.to_hard_filters(request.authority_bounds.filters)
            # Keep grounded hanok constraints even if the model omits the region
            # or reduces a walking request to the generic hanok family.
            categories = frame.filters.category_codes or ()
            if frame.operation == "RECOMMEND" and any(c.startswith("HANOK") for c in categories):
                proposed_filters = proposed_filters.model_copy(update={
                    "region_codes": frame.filters.region_codes or proposed_filters.region_codes,
                    "category_codes": categories,
                })

        return self._build(request, {
            "route": route, "retrievalMode": mode, "reasonCodes": [reason],
            "questionFrame": {"operation": frame.operation, "targetPlaceIds": frame.targets,
                              "subjectConceptCodes": frame.positive},
            "retrievalExpression": {"positiveConceptCodes": frame.positive,
                                    "negativeConceptCodes": frame.negative,
                                    "publicEntityIds": frame.targets},
            "requestedCanonicalFields": frame.fields, "proposedFilters": proposed_filters,
            "semanticQuery": frame.text if mode != "NONE" else None, "clarification": None,
            "stepSummary": summary,
            "failureCode": None,
            "contextTransition": (
                ContextTransition.RESET if ref_match.is_topic_shift else ContextTransition.CONTINUE
            ) if ref_match is not None else None,
        })

    def _clarify(
        self,
        request: SafeQueryRequest,
        error: InterpretationError,
        *,
        clarification_model: Clarification | None = None,
    ) -> PlanProposal:
        reason_str = str(error.reason)
        failure_code = (
            FailureReasonCode.OUT_OF_SCOPE
            if reason_str == "UNSUPPORTED_SCOPE"
            else FailureReasonCode.CLARIFY_NEEDED
        )
        summary = StepSummary(
            interpretation_status="CLARIFICATION_REQUIRED",
            llm_used=True,
            decision="ASK",
            decision_reason=reason_str,
            versions=StepSummaryVersions(
                corpus_revision=request.versions.corpus_revision,
                prompt_version=self._llm_parser.config.prompt_version,
            ),
        )
        clarification_payload = (
            clarification_model.model_dump(mode="json", by_alias=True)
            if clarification_model is not None
            else {
                "reason": error.reason,
                "questionCode": CLARIFICATION_QUESTIONS[error.reason],
            }
        )
        return self._build(request, {
            "route": "CLARIFY_OR_SCOPE", "retrievalMode": "NONE", "reasonCodes": [error.reason],
            "questionFrame": {"operation": "EXPLAIN", "targetPlaceIds": [],
                              "subjectConceptCodes": []},
            "retrievalExpression": {"positiveConceptCodes": [], "negativeConceptCodes": [],
                                    "publicEntityIds": []},
            "requestedCanonicalFields": [], "proposedFilters": request.authority_bounds.filters,
            "semanticQuery": None,
            "clarification": clarification_payload,
            "stepSummary": summary,
            "failureCode": failure_code,
        })

    @staticmethod
    def _build(request: SafeQueryRequest, body: dict[str, object]) -> PlanProposal:
        draft = PlanProposal.model_validate({
            **body, "schemaVersion": "ai-plan-proposal.v1", "planVersion": "ai-query-plan.v1",
            "runId": request.run_id, "versions": request.versions, "limits": request.limits,
            "planHash": "sha256:" + "0" * 64,
        })
        plan = draft.model_copy(update={"plan_hash": compute_plan_hash(draft)})
        validate_plan(request, plan)
        return plan
