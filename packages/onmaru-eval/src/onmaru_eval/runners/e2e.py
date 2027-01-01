"""End-to-end evaluation runner measuring grounding, constraints, and latency (Issue #122)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from onmaru_ai.contracts import (
    ApprovedQueryPlan,
    SafeQueryRequest,
    Versions,
    validate_approval,
    validate_plan,
)
from onmaru_ai.contracts.models import ConversationContext, PlanProposal
from onmaru_ai.generation import EvidenceGenerator, GenerationInput
from onmaru_ai.observability import InMemoryTelemetrySink
from onmaru_ai.providers.gemini.adapter import GeminiAdapter
from onmaru_ai.providers.gemini.models import GeminiConfig, GeminiPricing
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.planner import QueryPlanner
from onmaru_eval.llm.recorder import LLMRecorder
from onmaru_eval.llm.transport import CassetteGeminiTransport
from onmaru_eval.models import (
    CaseExecutionResult,
    EvaluationCase,
    OutcomeType,
    RunnerSummary,
)
from onmaru_eval.runners.base import BaseRunner

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TurnPlanObservation:
    """Validated planning evidence; this is never an answered/grounded execution result."""

    request: SafeQueryRequest
    plan: PlanProposal

    @property
    def stage(self) -> Literal["PLAN_ONLY"]:
        return "PLAN_ONLY"

    @property
    def grounded(self) -> Literal[False]:
        return False


class E2ERunner(BaseRunner):
    """Executes full pipeline from query understanding through plan execution and verification."""

    def __init__(
        self,
        catalog: tuple[CatalogEntry, ...] = (),
        recorder: LLMRecorder | None = None,
        generation_input_loader: Callable[[EvaluationCase, ApprovedQueryPlan], GenerationInput]
        | None = None,
        transport: CassetteGeminiTransport | None = None,
        request_versions: Versions | None = None,
        model_name: str = "gemini-2.5-flash",
        api_key: str = "offline-evaluation-only",
        generation_timeout: float = 1,
    ) -> None:
        self._catalog = catalog
        self._generation_timeout = generation_timeout
        self._planner = QueryPlanner(catalog=catalog)
        self._recorder = recorder or LLMRecorder(mode="PLAYBACK_ONLY")
        self._generation_input_loader = generation_input_loader
        self._request_versions = request_versions
        self._generator = EvidenceGenerator(GeminiAdapter(
            GeminiConfig("eval", model_name, 2048, GeminiPricing(0, 0)),
            transport or CassetteGeminiTransport(self._recorder),
            api_key=api_key,
            telemetry_sink=InMemoryTelemetrySink(),
        ))

    @property
    def name(self) -> str:
        return "e2e"

    @property
    def request_versions(self) -> Versions | None:
        return self._request_versions

    def run_case(
        self, case: EvaluationCase, *, recommendation_only: bool = False,
    ) -> CaseExecutionResult:
        result = self._run_case(case, recommendation_only=recommendation_only)
        return result.model_copy(update={"tags": case.tags})

    def run_turn(
        self, case: EvaluationCase, *, conversation_context: ConversationContext,
        recommendation_only: bool = False,
    ) -> CaseExecutionResult:
        result = self._run_case(
            case, conversation_context=conversation_context,
            recommendation_only=recommendation_only,
        )
        return result.model_copy(update={"tags": case.tags})

    def observe_plan(
        self, case: EvaluationCase, *, conversation_context: ConversationContext | None = None,
    ) -> TurnPlanObservation:
        req_payload = {
            "schemaVersion": "ai-safe-query.v1",
            "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
            "safeQuery": case.query,
            "confirmedContext": {
                "regionCode": None,
                "pinnedPlaceIds": [],
                "excludedPlaceIds": [],
                "lastConfirmedPlaceIds": [],
                **case.context,
            },
            "authorityBounds": {
                "filters": {
                    "filterHash": "sha256:" + "a" * 64,
                    "publicOnly": True,
                    "placeIds": None,
                    "regionCodes": None,
                    "categoryCodes": None,
                    "pinnedPlaceIds": [],
                    "excludedPlaceIds": [],
                },
                "allowedCanonicalFields": [
                    "PUBLIC_ADDRESS",
                    "REGION_CODE",
                    "CATEGORY_CODE",
                    "PUBLIC_STATUS",
                ],
                **case.authority_bounds,
            },
            "versions": {
                "corpusRevision": "corpus-1",
                "configHash": "sha256:" + "a" * 64,
                "questionDictionaryVersion": "questions-1",
                "sourceRevocationSequence": 7,
            },
            "limits": {
                "bm25K": 20,
                "vectorK": 20,
                "rerankK": 30,
                "evidenceK": 12,
                "maxPlaces": 5,
            },
        }

        if self._request_versions is not None:
            req_payload["versions"] = self._request_versions.model_dump(by_alias=True)

        if conversation_context is not None:
            req_payload["conversationContext"] = conversation_context.model_dump(by_alias=True)
        req = SafeQueryRequest.model_validate(req_payload)
        plan = self._planner.plan(req)
        validate_plan(req, plan)
        return TurnPlanObservation(request=req, plan=plan)

    def _run_case(
        self, case: EvaluationCase, *, conversation_context: ConversationContext | None = None,
        recommendation_only: bool = False,
    ) -> CaseExecutionResult:
        start_time = time.perf_counter()

        try:
            observation = self.observe_plan(case, conversation_context=conversation_context)
            req, plan = observation.request, observation.plan
        except Exception as err:
            elapsed_ms = (time.perf_counter() - start_time) * 1000
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome="ERROR",
                observed={"latencyMs": elapsed_ms, "error": str(err), "grounded": False},
                errorMessage=f"Plan generation failed: {err}",
            )

        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        planning_observed = {
            "questionFrame": plan.question_frame.model_dump(mode="json", by_alias=True),
            "proposedFilters": plan.proposed_filters.model_dump(mode="json", by_alias=True),
            "clarification": (
                plan.clarification.model_dump(mode="json", by_alias=True)
                if plan.clarification is not None else None
            ),
        }

        # Handle clarify / scope outcomes
        if plan.route == "CLARIFY_OR_SCOPE":
            outcome: OutcomeType = (
                "NECESSARY_CLARIFICATION" if not case.is_answerable else "UNNECESSARY_CLARIFICATION"
            )
            passed = not case.is_answerable
            return CaseExecutionResult(
                caseId=case.id,
                passed=passed,
                isAnswerable=case.is_answerable,
                outcome=outcome,
                observed={
                    **planning_observed,
                    "route": plan.route,
                    "reason": plan.clarification.reason if plan.clarification else None,
                    "latencyMs": elapsed_ms,
                    "grounded": False,
                },
                errorMessage=None if passed else "Answerable query was falsely clarified",
            )

        # Simulate approved plan execution
        query_grant_id = (
            "qg_" + "a" * 43
            if plan.route in ("SQL_ONLY", "SQL_PLUS_RETRIEVAL") else None
        )
        approved_plan = ApprovedQueryPlan.model_validate(
            {
                "schemaVersion": "ai-approved-plan.v1",
                "planVersion": "ai-query-plan.v1",
                "runId": plan.run_id,
                "approvedPlanHash": plan.plan_hash,
                "approvedRoute": plan.route,
                "approvedRetrievalMode": plan.retrieval_mode,
                "approvedFilters": plan.proposed_filters.model_dump(by_alias=True),
                "approvedCanonicalFields": plan.requested_canonical_fields,
                "semanticQuery": plan.semantic_query,
                "versions": plan.versions.model_dump(by_alias=True),
                "queryGrantId": query_grant_id,
            }
        )

        try:
            validate_approval(req, plan, approved_plan)
        except Exception as err:
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome="ERROR",
                observed={"latencyMs": elapsed_ms, "approvalError": str(err), "grounded": False},
                errorMessage=f"Approval validation failed: {err}",
            )

        # Check constraint violation
        constraint_violated = False
        if (
            approved_plan.approved_filters.place_ids
            and approved_plan.approved_filters.excluded_place_ids
            and (
                set(approved_plan.approved_filters.place_ids)
                & set(approved_plan.approved_filters.excluded_place_ids)
            )
        ):
            constraint_violated = True

        generation_error: str | None = None
        proposal = None
        proposal_payload = None
        try:
            if constraint_violated:
                generation_error = "CONSTRAINT_VIOLATION"
                raise ValueError("Approved constraints conflict")
            if recommendation_only and plan.question_frame.operation != "RECOMMEND":
                generation_error = "UNSUPPORTED_OPERATION"
                raise ValueError("Dialog generation supports recommendation only")
            if self._generation_input_loader is None:
                generation_error = "RUNTIME_NOT_CONFIGURED"
                raise ValueError("Generation input loader is not configured")
            data = self._generation_input_loader(case, approved_plan)
            if data.approved_plan != approved_plan:
                raise ValueError("Generation input does not match approved plan")
            generated = asyncio.run(
                self._generator.generate(data, timeout_seconds=self._generation_timeout)
            )
            if generated.fallback is not None:
                generation_error = generated.fallback.value
                raise ValueError(generated.fallback.value)
            candidate_proposal = generated.proposal
            if not candidate_proposal.places:
                raise ValueError("Generation produced no grounded places")
            proposal_payload = candidate_proposal.model_dump(mode="json", by_alias=True)
            proposal = candidate_proposal
        except Exception as error:
            proposal = None
            proposal_payload = None
            generation_error = generation_error or type(error).__name__
        grounded = proposal is not None and generation_error is None and not constraint_violated
        passed = case.is_answerable and grounded
        outcome = "ANSWERED" if passed else "ERROR"

        observed: dict[str, Any] = {
            **planning_observed,
            "route": plan.route,
            "retrievalMode": plan.retrieval_mode,
            "latencyMs": round((time.perf_counter() - start_time) * 1000, 2),
            "constraintViolated": constraint_violated,
            "grounded": grounded,
            "generationError": generation_error,
            "proposal": proposal_payload,
        }

        return CaseExecutionResult(
            caseId=case.id,
            passed=passed,
            isAnswerable=case.is_answerable,
            outcome=outcome,
            observed=observed,
            errorMessage=("Constraint violation in plan filters" if constraint_violated
                          else generation_error),
        )

    def run_suite(self, cases: Sequence[EvaluationCase]) -> RunnerSummary:
        results = [self.run_case(case) for case in cases]
        passed = sum(1 for r in results if r.passed)
        failed = len(results) - passed
        pass_rate = round(passed / len(results), 4) if results else 1.0
        return RunnerSummary(
            name=self.name,
            totalCases=len(results),
            passedCases=passed,
            failedCases=failed,
            passRate=pass_rate,
            results=tuple(results),
        )
