"""Multi-turn conversation dialog runner (Issue #122)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from onmaru_ai.contracts import SafeQueryRequest, validate_plan
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.planner import QueryPlanner
from onmaru_eval.models import (
    CaseExecutionResult,
    EvaluationCase,
    OutcomeType,
    RunnerSummary,
)
from onmaru_eval.runners.base import BaseRunner

logger = logging.getLogger(__name__)


class DialogRunner(BaseRunner):
    """Executes multi-turn exploration dialogs.

    Maintains conversation context state across turns.
    """

    def __init__(self, catalog: tuple[CatalogEntry, ...] = ()) -> None:
        self._catalog = catalog
        self._planner = QueryPlanner(catalog=catalog)

    @property
    def name(self) -> str:
        return "dialog"

    def run_case(self, case: EvaluationCase) -> CaseExecutionResult:
        # Multi-turn turns can be provided in case.context or case.expected
        turns_data = case.context.get("turns", [])
        if not turns_data:
            # Single turn evaluation with context
            return self._run_single_turn(case)

        # Multi-turn sequence
        context_state: dict[str, Any] = dict(case.context.get("initialContext", {}))
        all_passed = True
        turn_results: list[dict[str, Any]] = []

        for turn in turns_data:
            if turn.get("role") != "user":
                continue
            query = turn.get("query", "")
            req_payload = {
                "schemaVersion": "ai-safe-query.v1",
                "runId": "45e6a7f5-31bc-469d-9e30-6f510a1dc497",
                "safeQuery": query,
                "confirmedContext": {
                    "regionCode": context_state.get("regionCode"),
                    "pinnedPlaceIds": context_state.get("pinnedPlaceIds", []),
                    "excludedPlaceIds": context_state.get("excludedPlaceIds", []),
                    "lastConfirmedPlaceIds": context_state.get("lastConfirmedPlaceIds", []),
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

            try:
                req = SafeQueryRequest.model_validate(req_payload)
                plan = self._planner.plan(req)
                validate_plan(req, plan)
                turn_ok = True
                # Update context state with plan targets
                if plan.question_frame.target_place_ids:
                    context_state["lastConfirmedPlaceIds"] = list(
                        plan.question_frame.target_place_ids
                    )
                if plan.proposed_filters.region_codes:
                    context_state["regionCode"] = plan.proposed_filters.region_codes[0]
            except Exception as err:
                turn_ok = False
                all_passed = False
                turn_results.append({"query": query, "error": str(err)})
                break

            turn_results.append(
                {
                    "query": query,
                    "route": plan.route,
                    "passed": turn_ok,
                }
            )

        outcome: OutcomeType = "ANSWERED" if all_passed else "ERROR"
        return CaseExecutionResult(
            caseId=case.id,
            passed=all_passed,
            isAnswerable=case.is_answerable,
            outcome=outcome,
            observed={"turnCount": len(turns_data), "turns": turn_results},
            errorMessage=None if all_passed else "One or more dialog turns failed",
        )

    def _run_single_turn(self, case: EvaluationCase) -> CaseExecutionResult:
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
        try:
            req = SafeQueryRequest.model_validate(req_payload)
            plan = self._planner.plan(req)
            validate_plan(req, plan)
            return CaseExecutionResult(
                caseId=case.id,
                passed=True,
                isAnswerable=case.is_answerable,
                outcome="ANSWERED",
                observed={"route": plan.route},
            )
        except Exception as err:
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome="ERROR",
                observed={"error": str(err)},
                errorMessage=str(err),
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
