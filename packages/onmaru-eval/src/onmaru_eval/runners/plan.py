"""Query Planner (Plan) runner for onmaru-eval."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from onmaru_ai import contracts as api
from onmaru_ai.contracts import PlanProposal, validate_plan
from onmaru_ai.query import CatalogEntry, QueryPlanner
from onmaru_eval.models import (
    CaseExecutionResult,
    EvaluationCase,
    OutcomeType,
    RunnerSummary,
)
from onmaru_eval.runners.base import DEFAULT_CATALOG, build_safe_query_request


class QueryPlannerRunner:
    """Runner for Query Planner: routes, filters, plan generation, and BE contract checks."""

    def __init__(self, catalog: tuple[CatalogEntry, ...] = DEFAULT_CATALOG) -> None:
        self.catalog = catalog
        self.planner = QueryPlanner(catalog=catalog)

    def run_case(self, case: EvaluationCase) -> CaseExecutionResult:
        res = self._run_case_internal(case)
        if case.tags and not res.tags:
            return res.model_copy(update={"tags": case.tags})
        return res

    def _run_case_internal(self, case: EvaluationCase) -> CaseExecutionResult:
        request = build_safe_query_request(case)
        expected = case.expected

        try:
            plan = self.planner.plan(request)
            assert isinstance(plan, PlanProposal)
            validate_plan(request, plan)
        except Exception as err:
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome="ERROR",
                observed={"exception": type(err).__name__, "message": str(err)},
                errorMessage=f"Plan execution or validation raised: {err}",
            )

        observed: dict[str, Any] = {
            "route": plan.route,
            "retrievalMode": plan.retrieval_mode,
            "proposedFilters": plan.proposed_filters.model_dump(by_alias=True),
        }

        if plan.clarification is not None:
            observed["clarification"] = {
                "reason": plan.clarification.reason,
                "questionCode": plan.clarification.question_code,
            }

        # Check route expectations
        if expected.route == "CLARIFY_OR_SCOPE" or expected.status in ("REJECTED", "CLARIFY"):
            if plan.route != "CLARIFY_OR_SCOPE":
                return CaseExecutionResult(
                    caseId=case.id,
                    passed=False,
                    isAnswerable=case.is_answerable,
                    outcome="ANSWERED",
                    observed=observed,
                    errorMessage=f"Expected route CLARIFY_OR_SCOPE, got {plan.route}",
                )

            # Route is CLARIFY_OR_SCOPE
            actual_reason = plan.clarification.reason if plan.clarification else None
            matches_reason = (expected.reason is None) or (expected.reason == actual_reason)
            outcome: OutcomeType = (
                "NECESSARY_CLARIFICATION" if not case.is_answerable else "UNNECESSARY_CLARIFICATION"
            )
            if matches_reason:
                return CaseExecutionResult(
                    caseId=case.id,
                    passed=True,
                    isAnswerable=case.is_answerable,
                    outcome=outcome,
                    observed=observed,
                )
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome=outcome,
                observed=observed,
                errorMessage=f"Reason mismatch: expected {expected.reason}, got {actual_reason}",
            )

        # Case expected a normal answerable route
        if plan.route == "CLARIFY_OR_SCOPE":
            clarify_err_reason = plan.clarification.reason if plan.clarification else "UNKNOWN"
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome="UNNECESSARY_CLARIFICATION",
                observed=observed,
                errorMessage=(
                    f"Query was falsely clarified/scoped with reason: {clarify_err_reason}"
                ),
            )

        errors: list[str] = []
        if expected.route is not None and plan.route != expected.route:
            errors.append(f"route mismatch: expected {expected.route}, got {plan.route}")

        expected_mode = expected.retrieval_mode or expected.route
        if expected_mode is not None and plan.retrieval_mode != expected_mode:
            errors.append(
                f"retrieval_mode mismatch: expected {expected_mode}, got {plan.retrieval_mode}"
            )

        if expected.operation and plan.question_frame.operation != expected.operation:
            errors.append(
                f"operation mismatch: expected {expected.operation}, "
                f"got {plan.question_frame.operation}"
            )

        if expected.targets:
            actual_targets = list(plan.question_frame.target_place_ids)
            if actual_targets != list(expected.targets):
                errors.append(
                    f"targets mismatch: expected {expected.targets}, got {actual_targets}"
                )

        if expected.regions:
            observed_regions = list(plan.proposed_filters.region_codes or ())
            if observed_regions != list(expected.regions):
                errors.append(
                    f"regions mismatch: expected {list(expected.regions)}, got {observed_regions}"
                )

        if expected.pins:
            observed_pins = list(plan.proposed_filters.pinned_place_ids)
            if observed_pins != list(expected.pins):
                errors.append(f"pins mismatch: expected {list(expected.pins)}, got {observed_pins}")

        if expected.excludes:
            observed_excludes = list(plan.proposed_filters.excluded_place_ids)
            if observed_excludes != list(expected.excludes):
                errors.append(
                    f"excludes mismatch: expected {list(expected.excludes)}, "
                    f"got {observed_excludes}"
                )

        observed["expectationsChecked"] = True
        if errors:
            return CaseExecutionResult(
                caseId=case.id,
                passed=False,
                isAnswerable=case.is_answerable,
                outcome="EXPECTATION_MISMATCH",
                observed=observed,
                errorMessage="; ".join(errors),
            )

        return CaseExecutionResult(
            caseId=case.id,
            passed=True,
            isAnswerable=case.is_answerable,
            outcome="ANSWERED",
            observed=observed,
        )

    def run_suite(self, cases: Sequence[EvaluationCase]) -> RunnerSummary:
        results = [self.run_case(case) for case in cases]
        passed = sum(1 for r in results if r.passed)
        total = len(results)
        failed = total - passed
        pass_rate = round(passed / total, 4) if total > 0 else 1.0

        return RunnerSummary(
            name="plan",
            totalCases=total,
            passedCases=passed,
            failedCases=failed,
            passRate=pass_rate,
            results=tuple(results),
        )

    @staticmethod
    def check_be_contract_fixtures(fixture_dir: Path | None = None) -> list[CaseExecutionResult]:
        """Verify Spring BE authority contract fixtures without duplicating Java logic."""
        if fixture_dir is None:
            # Look in standard repo locations
            candidates = [
                Path("tests/contracts/fixtures"),
                Path(__file__).parents[5] / "tests/contracts/fixtures",
            ]
            for c in candidates:
                if c.exists() and c.is_dir():
                    fixture_dir = c
                    break

        if fixture_dir is None or not fixture_dir.exists():
            return []

        results: list[CaseExecutionResult] = []
        for path in sorted(fixture_dir.glob("*.json")):
            case_id = f"contract:{path.stem}"
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as e:
                results.append(
                    CaseExecutionResult(
                        caseId=case_id,
                        passed=False,
                        isAnswerable=False,
                        outcome="ERROR",
                        errorMessage=f"Failed to read fixture: {e}",
                    )
                )
                continue

            model_name = data.get("model")
            expected_decision = data.get("expected")
            schema_valid = data.get("schemaValid", True)

            if model_name not in api.CONTRACT_MODELS:
                continue

            model_cls = api.CONTRACT_MODELS[model_name]
            payload = data.get("payload", {})

            if not schema_valid or expected_decision == "INVALID_PAYLOAD":
                try:
                    model_cls.model_validate(payload)
                    results.append(
                        CaseExecutionResult(
                            caseId=case_id,
                            passed=False,
                            isAnswerable=False,
                            outcome="ERROR",
                            errorMessage=(
                                "Expected schema invalidity or ValidationError, "
                                "but payload validated"
                            ),
                        )
                    )
                except ValidationError:
                    results.append(
                        CaseExecutionResult(
                            caseId=case_id,
                            passed=True,
                            isAnswerable=False,
                            outcome="NECESSARY_CLARIFICATION",
                            observed={"schemaValid": False},
                        )
                    )
                continue

            try:
                parsed_payload = model_cls.model_validate(payload)
            except ValidationError as err:
                results.append(
                    CaseExecutionResult(
                        caseId=case_id,
                        passed=False,
                        isAnswerable=False,
                        outcome="ERROR",
                        errorMessage=f"Unexpected ValidationError: {err}",
                    )
                )
                continue

            context = data.get("context")
            if context is None:
                passed = expected_decision == "ACCEPT"
                results.append(
                    CaseExecutionResult(
                        caseId=case_id,
                        passed=passed,
                        isAnswerable=passed,
                        outcome="ANSWERED" if passed else "FALSE_REJECTION",
                        observed={"decision": "ACCEPT"},
                    )
                )
                continue

            try:
                request = api.SafeQueryRequest.model_validate(context["request"])
                proposal = api.PlanProposal.model_validate(context["proposal"])
                approved = api.ApprovedQueryPlan.model_validate(context["approved"])
                versions = api.Versions.model_validate(context["currentVersions"])
                revoked = tuple(
                    api.SourceRevision.model_validate(item) for item in context["revokedSources"]
                )

                if isinstance(parsed_payload, api.PlanProposal):
                    api.validate_plan(request, parsed_payload, current_versions=versions)
                elif isinstance(parsed_payload, api.ApprovedQueryPlan):
                    api.validate_approval(
                        request, proposal, parsed_payload, current_versions=versions
                    )
                else:
                    assert isinstance(
                        parsed_payload,
                        (
                            api.CandidateSet,
                            api.EvidenceSet,
                            api.ValidatedProposal,
                            api.ProgressEvent,
                        ),
                    )
                    evidence = api.EvidenceSet.model_validate(context["evidence"])
                    api.validate_artifact(
                        parsed_payload,
                        approved,
                        current_versions=versions,
                        revoked_sources=revoked,
                        evidence_set=evidence,
                    )

                passed = expected_decision == "ACCEPT"
                contract_outcome: OutcomeType = "ANSWERED" if passed else "FALSE_REJECTION"
                results.append(
                    CaseExecutionResult(
                        caseId=case_id,
                        passed=passed,
                        isAnswerable=passed,
                        outcome=contract_outcome,
                        observed={"decision": "ACCEPT"},
                        errorMessage=(
                            None
                            if passed
                            else f"Expected rejection {expected_decision}, but was accepted"
                        ),
                    )
                )
            except api.ContractViolation as err:
                expected_rejection = expected_decision == err.code
                results.append(
                    CaseExecutionResult(
                        caseId=case_id,
                        passed=expected_rejection,
                        isAnswerable=False,
                        outcome="NECESSARY_CLARIFICATION" if expected_rejection else "ERROR",
                        observed={"contractViolation": err.code},
                        errorMessage=(
                            None
                            if expected_rejection
                            else f"Expected {expected_decision}, got {err.code}"
                        ),
                    )
                )
            except Exception as err:
                results.append(
                    CaseExecutionResult(
                        caseId=case_id,
                        passed=False,
                        isAnswerable=False,
                        outcome="ERROR",
                        errorMessage=f"Unexpected error: {err}",
                    )
                )

        return results
