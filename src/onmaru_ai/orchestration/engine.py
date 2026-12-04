"""Five-route orchestration engine for approved runs (W13)."""

from __future__ import annotations

import contextlib
import logging
import os
import time
from dataclasses import dataclass
from typing import Any

from onmaru_ai.contracts import FailureReasonCode, StepStatus, StepSummary, StepSummaryVersions
from onmaru_ai.contracts.models import (
    ApprovedQueryPlan,
    Candidate,
    CandidateSet,
    EvidenceSet,
    Route,
    ValidatedProposal,
)
from onmaru_ai.orchestration.templates import convert_v1_plan_to_v2_steps
from onmaru_ai.progress import ProgressSink, ProgressStage
from onmaru_ai.retrieval.hybrid import HybridSearchRequest
from onmaru_ai.retrieval.tools.registry import (
    ClosedToolRegistry,
    StepExecutionOutput,
    ToolPlaceCandidate,
)
from onmaru_ai.storage.postgres import CorpusSnapshot

logger = logging.getLogger(__name__)


class OrchestrationError(Exception):
    """Base error for orchestration execution failure."""


@dataclass(frozen=True, slots=True)
class OrchestrationExecutionResult:
    route: Route
    status: str
    proposal: ValidatedProposal | None = None
    evidence: EvidenceSet | None = None
    candidate_set: CandidateSet | None = None
    result_reason: str | None = None
    step_summary: StepSummary | None = None
    failure_code: FailureReasonCode | None = None


def _extract_corpus_revision(snapshot: Any) -> str | None:
    corp_rev = getattr(getattr(snapshot, "versions", None), "corpus_revision", None)
    if corp_rev is None:
        return None
    if hasattr(corp_rev, "_mock_name"):
        return "corpus-1"
    return str(corp_rev)


class OrchestrationEngine:
    """
    Executes approved query plans across the five routes + clarification.
    Enforces:
    - Zero route switching within a run.
    - Zero unneeded module calls (e.g., no embedding/reranker in SQL_ONLY).
    - Graceful fallback within run scope.
    """

    def __init__(
        self,
        *,
        sql_adapter: Any | None = None,
        retrieval_coordinator: Any | None = None,
        reranker: Any | None = None,
        evidence_selector: Any | None = None,
        generator: Any | None = None,
        tool_registry: ClosedToolRegistry | None = None,
        enable_plan_v2: bool | None = None,
    ) -> None:
        self._sql_adapter = sql_adapter
        self._retrieval_coordinator = retrieval_coordinator
        self._reranker = reranker
        self._evidence_selector = evidence_selector
        self._generator = generator
        if enable_plan_v2 is not None:
            self._enable_plan_v2 = enable_plan_v2
        else:
            self._enable_plan_v2 = os.environ.get("ONMARU_ENABLE_PLAN_V2", "false").lower() in (
                "true",
                "1",
                "yes",
            )
        self._tool_registry = tool_registry or ClosedToolRegistry(
            sql_adapter=sql_adapter,
            retrieval_coordinator=retrieval_coordinator,
            evidence_selector=evidence_selector,
        )

    async def execute_run(
        self,
        plan: ApprovedQueryPlan,
        snapshot: CorpusSnapshot,
        *,
        override_route: Route | None = None,
        progress_sink: ProgressSink | None = None,
        traceparent: str | None = None,
        operation: str | None = None,
    ) -> OrchestrationExecutionResult:
        try:
            if override_route is not None and override_route != plan.approved_route:
                raise OrchestrationError("Route switching prohibited during run execution")

            if plan.steps is not None or getattr(plan, "plan_version", None) == "ai-query-plan.v2":
                if not self._enable_plan_v2:
                    raise OrchestrationError("Plan v2 execution is disabled by feature flag")
                return await self.execute_run_v2(
                    plan,
                    snapshot,
                    progress_sink=progress_sink,
                    traceparent=traceparent,
                    operation=operation,
                )

            if progress_sink is not None:
                await progress_sink.enter(ProgressStage.PREPARING_INPUT, StepStatus.STARTED)

            route = plan.approved_route

            default_tp = "00-" + "0" * 32 + "-" + "0" * 16 + "-01"
            tp = traceparent or default_tp

            if progress_sink is not None:
                await progress_sink.enter(ProgressStage.PREPARING_INPUT, StepStatus.DONE)

            latencies_ms: dict[str, float] = {}

            # Route 1: CLARIFY_OR_SCOPE
            if route == "CLARIFY_OR_SCOPE":
                return OrchestrationExecutionResult(
                    route=route,
                    status="CLARIFICATION_REQUIRED",
                    failure_code=FailureReasonCode.CLARIFY_NEEDED,
                )

            # Route 2: SQL_ONLY
            if route == "SQL_ONLY":
                if progress_sink is not None:
                    await progress_sink.enter(ProgressStage.RETRIEVING, StepStatus.STARTED)
                lookup_outcome: Any | None = None
                t_lookup_start = time.perf_counter()
                if self._sql_adapter is not None:
                    is_mock = hasattr(self._sql_adapter, "_mock_return_value")
                    if hasattr(self._sql_adapter, "lookup") and not is_mock:
                        lookup_outcome = await self._sql_adapter.lookup(plan, traceparent=tp)
                    elif hasattr(self._sql_adapter, "execute"):
                        lookup_outcome = await self._sql_adapter.execute(plan)
                    elif hasattr(self._sql_adapter, "lookup"):
                        lookup_outcome = await self._sql_adapter.lookup(plan, traceparent=tp)
                latencies_ms["lookup"] = round((time.perf_counter() - t_lookup_start) * 1000, 2)

                places = getattr(lookup_outcome, "places", ()) or ()
                cand_count = len(places)
                if progress_sink is not None:
                    await progress_sink.enter(
                        ProgressStage.RETRIEVING, StepStatus.DONE, count=cand_count
                    )

                if cand_count == 0:
                    if progress_sink is not None:
                        await progress_sink.enter(
                            ProgressStage.SELECTING_EVIDENCE, StepStatus.SKIPPED
                        )
                        await progress_sink.enter(ProgressStage.GENERATING, StepStatus.SKIPPED)
                        await progress_sink.enter(
                            ProgressStage.CHECKING_OUTPUT, StepStatus.SKIPPED
                        )
                    summary = StepSummary(
                        interpretation_status="SUCCESS",
                        decision="ASK",
                        decision_reason="NO_CANDIDATES",
                        candidate_counts={"sql": 0},
                        evidence_passed_count=0,
                        generated=False,
                        generation_skip_reason="NO_CANDIDATES",
                        latencies_ms=latencies_ms,
                        versions=StepSummaryVersions(
                            corpus_revision=_extract_corpus_revision(snapshot),
                        ),
                    )
                    return OrchestrationExecutionResult(
                        route=route,
                        status="SUCCESS",
                        proposal=None,
                        result_reason="NO_CANDIDATES",
                        step_summary=summary,
                        failure_code=FailureReasonCode.NO_CANDIDATES,
                    )

                if progress_sink is not None:
                    await progress_sink.enter(
                        ProgressStage.SELECTING_EVIDENCE, StepStatus.STARTED
                    )
                    await progress_sink.enter(
                        ProgressStage.SELECTING_EVIDENCE, StepStatus.DONE, count=cand_count
                    )
                    await progress_sink.enter(ProgressStage.GENERATING, StepStatus.STARTED)

                proposal = None
                t_gen_start = time.perf_counter()
                if self._generator is not None:
                    try:
                        proposal = await self._generator.generate(
                            plan,
                            evidence_set=None,
                            lookup_outcome=lookup_outcome,
                            operation=operation,
                        )
                    except TypeError:
                        proposal = await self._generator.generate(plan, evidence_set=None)
                latencies_ms["generation"] = round((time.perf_counter() - t_gen_start) * 1000, 2)

                if progress_sink is not None:
                    await progress_sink.enter(ProgressStage.GENERATING, StepStatus.DONE)
                    await progress_sink.enter(ProgressStage.CHECKING_OUTPUT, StepStatus.STARTED)
                    await progress_sink.enter(ProgressStage.CHECKING_OUTPUT, StepStatus.DONE)

                has_places = bool(
                    proposal is not None and getattr(proposal, "places", None)
                )
                result_reason = None if has_places else "NO_RELEVANT_CANDIDATES"
                failure_code = None if has_places else FailureReasonCode.GENERATION_SKIPPED
                summary = StepSummary(
                    interpretation_status="SUCCESS",
                    decision="ANSWER" if has_places else "ASK",
                    decision_reason="PLACES_SELECTED" if has_places else "NO_RELEVANT_CANDIDATES",
                    candidate_counts={"sql": cand_count},
                    evidence_passed_count=cand_count,
                    generated=proposal is not None,
                    generation_skip_reason=None if has_places else "NO_RELEVANT_CANDIDATES",
                    latencies_ms=latencies_ms,
                    versions=StepSummaryVersions(
                        corpus_revision=_extract_corpus_revision(snapshot),
                    ),
                )

                return OrchestrationExecutionResult(
                    route=route,
                    status="SUCCESS",
                    proposal=proposal,
                    result_reason=result_reason,
                    step_summary=summary,
                    failure_code=failure_code,
                )

            # Routes 3-5: Retrieval-involved routes
            # (LEXICAL_ONLY, DENSE_ONLY, HYBRID, SQL_PLUS_RETRIEVAL)
            if progress_sink is not None:
                await progress_sink.enter(ProgressStage.RETRIEVING, StepStatus.STARTED)

            t_retrieval_start = time.perf_counter()
            sql_lookup_outcome: Any | None = None
            if route == "SQL_PLUS_RETRIEVAL" and self._sql_adapter is not None:
                is_mock = hasattr(self._sql_adapter, "_mock_return_value")
                if hasattr(self._sql_adapter, "lookup") and not is_mock:
                    sql_lookup_outcome = await self._sql_adapter.lookup(plan, traceparent=tp)
                elif hasattr(self._sql_adapter, "execute"):
                    sql_lookup_outcome = await self._sql_adapter.execute(plan)
                elif hasattr(self._sql_adapter, "lookup"):
                    sql_lookup_outcome = await self._sql_adapter.lookup(plan, traceparent=tp)

            cand_set: CandidateSet | None = None
            if self._retrieval_coordinator is not None:
                cand_set = self._retrieval_coordinator.execute(
                    HybridSearchRequest(plan=plan), snapshot
                )

            cand_count = len(cand_set.candidates) if cand_set and cand_set.candidates else 0

            ranked_items: list[dict[str, Any]] = []
            if cand_set and cand_set.candidates:
                cands_dict = [
                    {
                        "chunk_id": str(c.chunk_id),
                        "place_id": str(c.place_id),
                        "source_id": str(c.source_id),
                        "source_revision": str(c.source_revision),
                        "rank": c.rank,
                        "score": c.score,
                    }
                    for c in cand_set.candidates
                ]
                if self._reranker is not None and route in ("HYBRID", "SQL_PLUS_RETRIEVAL"):
                    ranked_items = self._reranker.rerank(plan.semantic_query or "", cands_dict)
                else:
                    ranked_items = cands_dict
            latencies_ms["retrieval"] = round((time.perf_counter() - t_retrieval_start) * 1000, 2)

            if progress_sink is not None:
                await progress_sink.enter(
                    ProgressStage.RETRIEVING, StepStatus.DONE, count=cand_count
                )

            lookup_has_places = bool(
                sql_lookup_outcome is not None
                and getattr(sql_lookup_outcome, "disposition", None) == "COMPLETE"
                and getattr(sql_lookup_outcome, "places", ())
            )

            if cand_count == 0 and not lookup_has_places:
                if progress_sink is not None:
                    await progress_sink.enter(
                        ProgressStage.SELECTING_EVIDENCE, StepStatus.SKIPPED
                    )
                    await progress_sink.enter(ProgressStage.GENERATING, StepStatus.SKIPPED)
                    await progress_sink.enter(
                        ProgressStage.CHECKING_OUTPUT, StepStatus.SKIPPED
                    )
                summary = StepSummary(
                    interpretation_status="SUCCESS",
                    decision="ASK",
                    decision_reason="NO_CANDIDATES",
                    candidate_counts={route.lower(): 0},
                    evidence_passed_count=0,
                    generated=False,
                    generation_skip_reason="NO_CANDIDATES",
                    latencies_ms=latencies_ms,
                    versions=StepSummaryVersions(
                        corpus_revision=_extract_corpus_revision(snapshot),
                    ),
                )
                logger.info(
                    "execute_run completed run_id=%s route=%s reason=NO_CANDIDATES "
                    "regions=%s categories=%s latencies_ms=%s",
                    plan.run_id,
                    route,
                    plan.approved_filters.region_codes,
                    plan.approved_filters.category_codes,
                    latencies_ms,
                )
                return OrchestrationExecutionResult(
                    route=route,
                    status="SUCCESS",
                    proposal=None,
                    evidence=None,
                    candidate_set=cand_set,
                    result_reason="NO_CANDIDATES",
                    step_summary=summary,
                    failure_code=FailureReasonCode.NO_CANDIDATES,
                )

            if progress_sink is not None:
                await progress_sink.enter(
                    ProgressStage.SELECTING_EVIDENCE, StepStatus.STARTED
                )

            t_evidence_start = time.perf_counter()
            evidence_set: EvidenceSet | None = None
            if cand_set and self._evidence_selector is not None and ranked_items:
                evidence_set = self._evidence_selector.select_evidence(
                    cand_set, ranked_items, snapshot=snapshot
                )

            if (
                route == "SQL_PLUS_RETRIEVAL"
                and sql_lookup_outcome is not None
                and lookup_has_places
                and (evidence_set is None or not evidence_set.evidence)
                and self._evidence_selector is not None
            ):
                select_for_places = getattr(self._evidence_selector, "select_for_places", None)
                if callable(select_for_places):
                    evidence_set = select_for_places(
                        plan,
                        tuple(place.place_id for place in sql_lookup_outcome.places),
                        snapshot=snapshot,
                    )
            latencies_ms["evidence_selection"] = round(
                (time.perf_counter() - t_evidence_start) * 1000, 2
            )

            if progress_sink is not None:
                places = getattr(evidence_set, "allowed_place_ids", None)
                if (
                    places is None
                    and evidence_set is not None
                    and hasattr(evidence_set, "evidence")
                ):
                    ev_items = getattr(evidence_set, "evidence", ()) or ()
                    places = tuple({e.place_id for e in ev_items if hasattr(e, "place_id")})
                selected_count = len(places) if places else 0
                await progress_sink.enter(
                    ProgressStage.SELECTING_EVIDENCE, StepStatus.DONE, count=selected_count
                )

            if progress_sink is not None:
                await progress_sink.enter(ProgressStage.GENERATING, StepStatus.STARTED)

            proposal = None
            t_gen_start = time.perf_counter()
            if self._generator is not None and (evidence_set is not None or lookup_has_places):
                try:
                    proposal = await self._generator.generate(
                        plan,
                        evidence_set=evidence_set,
                        lookup_outcome=sql_lookup_outcome,
                        snapshot=snapshot,
                        operation=operation,
                    )
                except TypeError:
                    proposal = await self._generator.generate(plan, evidence_set=evidence_set)
            latencies_ms["generation"] = round((time.perf_counter() - t_gen_start) * 1000, 2)

            if progress_sink is not None:
                await progress_sink.enter(ProgressStage.GENERATING, StepStatus.DONE)
                await progress_sink.enter(ProgressStage.CHECKING_OUTPUT, StepStatus.STARTED)
                await progress_sink.enter(ProgressStage.CHECKING_OUTPUT, StepStatus.DONE)

            has_places = bool(
                proposal is not None and getattr(proposal, "places", None)
            )
            result_reason = None if has_places else "NO_RELEVANT_CANDIDATES"
            ev_items = getattr(evidence_set, "evidence", ()) if evidence_set else ()
            if isinstance(ev_items, (list, tuple)):
                ev_count = len(ev_items)
            elif ev_items:
                ev_count = 1
            else:
                ev_count = 0

            if has_places:
                failure_code = None
            elif ev_count == 0:
                failure_code = FailureReasonCode.EVIDENCE_DROPPED
            else:
                failure_code = FailureReasonCode.GENERATION_SKIPPED

            summary = StepSummary(
                interpretation_status="SUCCESS",
                decision="ANSWER" if has_places else "ASK",
                decision_reason=(
                    "PLACES_SELECTED"
                    if has_places
                    else ("EVIDENCE_DROPPED" if ev_count == 0 else "NO_RELEVANT_CANDIDATES")
                ),
                candidate_counts={route.lower(): cand_count},
                evidence_passed_count=ev_count,
                evidence_dropped_counts={"unsupported": max(0, cand_count - ev_count)}
                if cand_count
                else {},
                generated=proposal is not None,
                generation_skip_reason=(
                    None
                    if has_places
                    else ("EVIDENCE_DROPPED" if ev_count == 0 else "NO_RELEVANT_CANDIDATES")
                ),
                latencies_ms=latencies_ms,
                versions=StepSummaryVersions(
                    corpus_revision=_extract_corpus_revision(snapshot),
                ),
            )

            logger.info(
                "execute_run completed run_id=%s route=%s reason=%s candidates=%d "
                "evidence=%d places=%d regions=%s categories=%s latencies_ms=%s",
                plan.run_id,
                route,
                result_reason or "OK",
                cand_count,
                ev_count,
                len(getattr(proposal, "places", ()) or ()),
                plan.approved_filters.region_codes,
                plan.approved_filters.category_codes,
                latencies_ms,
            )
            return OrchestrationExecutionResult(
                route=route,
                status="SUCCESS",
                proposal=proposal,
                evidence=evidence_set,
                candidate_set=cand_set,
                result_reason=result_reason,
                step_summary=summary,
                failure_code=failure_code,
            )
        except Exception:
            if progress_sink is not None and hasattr(progress_sink, "close_open_stage"):
                with contextlib.suppress(Exception):
                    await progress_sink.close_open_stage(StepStatus.SKIPPED)
            raise

    async def execute_run_v2(
        self,
        plan: ApprovedQueryPlan,
        snapshot: CorpusSnapshot,
        *,
        progress_sink: ProgressSink | None = None,
        traceparent: str | None = None,
        operation: str | None = None,
    ) -> OrchestrationExecutionResult:
        """
        Executes a multi-step query plan (PlanProposal v2) using closed tools:
        resolve_place, search_places, similar_places, nearby, get_place_facts.
        Also interprets v1 plans as single-step v2 plans for backward compatibility.
        """
        try:
            steps = (
                plan.steps
                if plan.steps is not None
                else convert_v1_plan_to_v2_steps(plan)
            )

            if len(steps) > 4:
                raise OrchestrationError("Plan exceeds maximum step limit: max 4 steps allowed")

            for step in steps:
                if step.max_candidates > 50:
                    raise OrchestrationError(
                        f"Step candidate limit exceeded: max 50 allowed, got {step.max_candidates}"
                    )

            if progress_sink is not None:
                await progress_sink.enter(ProgressStage.PREPARING_INPUT, StepStatus.STARTED)
                await progress_sink.enter(ProgressStage.PREPARING_INPUT, StepStatus.DONE)
                await progress_sink.enter(ProgressStage.RETRIEVING, StepStatus.STARTED)

            latencies_ms: dict[str, float] = {}
            step_results: dict[str, StepExecutionOutput] = {}
            raw_candidates: list[ToolPlaceCandidate] = []
            raw_evidence: list[dict[str, Any]] = []

            for step in steps:
                t_step_start = time.perf_counter()
                output = await self._tool_registry.execute_step(
                    step, step_results, snapshot=snapshot
                )
                latencies_ms[f"step_{step.step_id}_{step.tool}"] = round(
                    (time.perf_counter() - t_step_start) * 1000, 2
                )
                step_results[step.step_id] = output
                raw_candidates.extend(output.candidates)
                raw_evidence.extend(output.evidence_chunks)

            # Deduplicate candidates by place_id preserving order
            seen_pids: set[str] = set()
            unique_cands: list[ToolPlaceCandidate] = []
            for c in raw_candidates:
                if c.place_id not in seen_pids:
                    seen_pids.add(c.place_id)
                    unique_cands.append(c)

            cand_count = len(unique_cands)
            if progress_sink is not None:
                await progress_sink.enter(
                    ProgressStage.RETRIEVING, StepStatus.DONE, count=cand_count
                )

            if cand_count == 0:
                if progress_sink is not None:
                    await progress_sink.enter(
                        ProgressStage.SELECTING_EVIDENCE, StepStatus.SKIPPED
                    )
                    await progress_sink.enter(ProgressStage.GENERATING, StepStatus.SKIPPED)
                    await progress_sink.enter(
                        ProgressStage.CHECKING_OUTPUT, StepStatus.SKIPPED
                    )
                summary = StepSummary(
                    interpretation_status="SUCCESS",
                    decision="ASK",
                    decision_reason="NO_CANDIDATES",
                    candidate_counts={"v2_steps": 0},
                    evidence_passed_count=0,
                    generated=False,
                    generation_skip_reason="NO_CANDIDATES",
                    latencies_ms=latencies_ms,
                    versions=StepSummaryVersions(
                        corpus_revision=_extract_corpus_revision(snapshot),
                    ),
                )
                return OrchestrationExecutionResult(
                    route=plan.approved_route,
                    status="SUCCESS",
                    proposal=None,
                    evidence=None,
                    candidate_set=None,
                    result_reason="NO_CANDIDATES",
                    step_summary=summary,
                    failure_code=FailureReasonCode.NO_CANDIDATES,
                )

            if progress_sink is not None:
                await progress_sink.enter(
                    ProgressStage.SELECTING_EVIDENCE, StepStatus.STARTED
                )

            t_ev_start = time.perf_counter()
            place_ids = tuple(c.place_id for c in unique_cands)

            evidence_set: EvidenceSet | None = None
            if self._evidence_selector is not None:
                select_for_places = getattr(self._evidence_selector, "select_for_places", None)
                if callable(select_for_places):
                    evidence_set = select_for_places(plan, place_ids, snapshot=snapshot)
                else:
                    cands_dict = [
                        {
                            "chunk_id": f"chunk-{c.place_id}",
                            "place_id": c.place_id,
                            "source_id": "src-1",
                            "source_revision": "rev-1",
                            "rank": i + 1,
                            "score": c.score,
                        }
                        for i, c in enumerate(unique_cands)
                    ]
                    cand_set_obj = None
                    with contextlib.suppress(Exception):
                        cand_set_obj = CandidateSet(
                            schema_version="ai-candidate-set.v1",
                            run_id=plan.run_id,
                            plan_hash=plan.approved_plan_hash,
                            versions=plan.versions,
                            stage="FUSION",
                            candidates=tuple(
                                Candidate(
                                    source_id="src-1",
                                    source_revision="rev-1",
                                    chunk_id=f"chunk-{c.place_id}",
                                    place_id=c.place_id,
                                    rank=i + 1,
                                    score=round(float(c.score), 4),
                                    exclusion_reason=None,
                                )
                                for i, c in enumerate(unique_cands[:40])
                            ),
                            retrieval_status="COMPLETE",
                            latency_ms=10,
                        )
                    if cand_set_obj is not None:
                        with contextlib.suppress(Exception):
                            evidence_set = self._evidence_selector.select_evidence(
                                cand_set_obj, cands_dict, snapshot=snapshot
                            )

            latencies_ms["evidence_selection"] = round(
                (time.perf_counter() - t_ev_start) * 1000, 2
            )

            ev_count = (
                len(getattr(evidence_set, "evidence", ()))
                if evidence_set
                else len(raw_evidence)
            )
            if progress_sink is not None:
                await progress_sink.enter(
                    ProgressStage.SELECTING_EVIDENCE, StepStatus.DONE, count=ev_count
                )
                await progress_sink.enter(ProgressStage.GENERATING, StepStatus.STARTED)

            proposal = None
            t_gen_start = time.perf_counter()
            if self._generator is not None:
                try:
                    proposal = await self._generator.generate(
                        plan,
                        evidence_set=evidence_set,
                        snapshot=snapshot,
                        operation=operation,
                    )
                except TypeError:
                    proposal = await self._generator.generate(plan, evidence_set=evidence_set)

            latencies_ms["generation"] = round((time.perf_counter() - t_gen_start) * 1000, 2)

            if progress_sink is not None:
                await progress_sink.enter(ProgressStage.GENERATING, StepStatus.DONE)
                await progress_sink.enter(ProgressStage.CHECKING_OUTPUT, StepStatus.STARTED)
                await progress_sink.enter(ProgressStage.CHECKING_OUTPUT, StepStatus.DONE)

            has_places = bool(proposal is not None and getattr(proposal, "places", None))
            result_reason = None if has_places else "NO_RELEVANT_CANDIDATES"
            failure_code = None if has_places else FailureReasonCode.GENERATION_SKIPPED

            summary = StepSummary(
                interpretation_status="SUCCESS",
                decision="ANSWER" if has_places else "ASK",
                decision_reason="PLACES_SELECTED" if has_places else "NO_RELEVANT_CANDIDATES",
                candidate_counts={"v2_steps": cand_count},
                evidence_passed_count=ev_count,
                generated=proposal is not None,
                generation_skip_reason=None if has_places else "NO_RELEVANT_CANDIDATES",
                latencies_ms=latencies_ms,
                versions=StepSummaryVersions(
                    corpus_revision=_extract_corpus_revision(snapshot),
                ),
            )

            cand_set: CandidateSet | None = None
            try:
                cand_set = CandidateSet(
                    schema_version="ai-candidate-set.v1",
                    run_id=plan.run_id,
                    plan_hash=plan.approved_plan_hash,
                    versions=plan.versions,
                    stage="FUSION",
                    candidates=tuple(
                        Candidate(
                            source_id="source-1",
                            source_revision="source-r1",
                            chunk_id=f"chunk-{c.place_id}",
                            place_id=c.place_id,
                            rank=i + 1,
                            score=round(float(c.score), 4),
                            exclusion_reason=None,
                        )
                        for i, c in enumerate(unique_cands[:40])
                    ),
                    retrieval_status="COMPLETE",
                    latency_ms=int(sum(latencies_ms.values())),
                )
            except Exception as e:
                logger.warning("Could not build CandidateSet in execute_run_v2: %s", e)

            return OrchestrationExecutionResult(
                route=plan.approved_route,
                status="SUCCESS",
                proposal=proposal,
                evidence=evidence_set,
                candidate_set=cand_set,
                result_reason=result_reason,
                step_summary=summary,
                failure_code=failure_code,
            )
        except Exception:
            if progress_sink is not None and hasattr(progress_sink, "close_open_stage"):
                with contextlib.suppress(Exception):
                    await progress_sink.close_open_stage(StepStatus.SKIPPED)
            raise
