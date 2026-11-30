"""Pure plan proposal builder. Retrieval and all model calls belong to approved execution."""
from __future__ import annotations

from onmaru_ai.contracts import (
    ContractViolation,
    FailureReasonCode,
    PlanProposal,
    SafeQueryRequest,
    StepSummary,
    StepSummaryVersions,
    compute_plan_hash,
    validate_plan,
)
from onmaru_ai.contracts.models import RetrievalMode, Route
from onmaru_ai.contracts.vocabulary import CLARIFICATION_QUESTIONS, PlanReasonCode

from .dictionary import DICTIONARY_VERSION, EXACT_CONCEPTS, CatalogEntry
from .interpretation import Interpretation, InterpretationError, interpret
from .llm_parser import LLMQueryParser


def retrieval_mode(frame: Interpretation) -> RetrievalMode:
    if frame.is_partial:
        if not frame.positive and not frame.targets and not frame.negative and not frame.fields:
            return "DENSE_ONLY"
        return "HYBRID"
    if frame.has_negation or frame.operation in ("COMPARE", "REFINE"):
        return "HYBRID"
    if not frame.negative and len(frame.targets) + len(frame.positive) == 1:
        if frame.targets or set(frame.positive) <= EXACT_CONCEPTS:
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
    ) -> None:
        self._catalog = catalog
        self._llm_parser = llm_parser or LLMQueryParser(catalog=catalog)

    def plan(self, request: SafeQueryRequest) -> PlanProposal:
        if request.versions.question_dictionary_version != DICTIONARY_VERSION:
            raise ContractViolation("VERSION_MISMATCH")

        # Parse with LLM parser (runs in shadow mode or active mode)
        llm_result = self._llm_parser.parse(request)

        try:
            frame = interpret(request, self._catalog)
        except InterpretationError as error:
            return self._clarify(request, error)
        mode = retrieval_mode(frame) if frame.has_body else "NONE"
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
            llm_used=True,
            llm_fallback=llm_result.is_fallback,
            decision="ANSWER",
            decision_reason=str(reason),
            versions=StepSummaryVersions(
                corpus_revision=request.versions.corpus_revision,
                prompt_version=self._llm_parser.config.prompt_version,
            ),
        )

        proposed_filters = (
            llm_result.frame.to_hard_filters(request.authority_bounds.filters)
            if (not self._llm_parser.config.shadow_mode and not llm_result.is_fallback)
            else frame.filters
        )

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
        })

    def _clarify(self, request: SafeQueryRequest, error: InterpretationError) -> PlanProposal:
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
        return self._build(request, {
            "route": "CLARIFY_OR_SCOPE", "retrievalMode": "NONE", "reasonCodes": [error.reason],
            "questionFrame": {"operation": "EXPLAIN", "targetPlaceIds": [],
                              "subjectConceptCodes": []},
            "retrievalExpression": {"positiveConceptCodes": [], "negativeConceptCodes": [],
                                    "publicEntityIds": []},
            "requestedCanonicalFields": [], "proposedFilters": request.authority_bounds.filters,
            "semanticQuery": None,
            "clarification": {"reason": error.reason,
                              "questionCode": CLARIFICATION_QUESTIONS[error.reason]},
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
