"""Opt-in dialog evaluation; contexts come only from actual validated execution.

The trusted local harness owns runtime factories/snapshots. No DSN, credentials,
model factory, or assistant/expected/contextState inputs are consumed here.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from copy import deepcopy
from typing import Any, Literal

from pydantic import Field, StrictBool, computed_field, model_validator

from onmaru_ai.contracts.models import (
    ConversationContext,
    DialogTurnSummary,
    HardFilters,
    LastResultPlace,
    QuestionFrame,
    ValidatedProposal,
)
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.query.references import ReferenceResolver
from onmaru_eval.models import CaseExpected, EvalModel, EvaluationCase, Route
from onmaru_eval.runners.e2e import E2ERunner


class DialogExpectation(EvalModel):
    route: Route | None = None
    operation: Literal["RECOMMEND", "EXPLAIN", "COMPARE", "REFINE"] | None = None
    targets: tuple[str, ...] | None = None
    clarification: bool | None = None
    result_place_ids: tuple[str, ...] | None = Field(default=None, alias="resultPlaceIds")
    grounded: StrictBool | None = None


class DialogTurn(EvalModel):
    turn_id: str | None = Field(default=None, alias="turnId", min_length=1)
    role: Literal["user"] = "user"
    query: str = Field(min_length=1, max_length=240)
    stage: Literal["GENERATE", "PLAN_ONLY"] = "GENERATE"
    expected: DialogExpectation | None = None


class DialogScenario(EvalModel):
    id: str
    turns: tuple[DialogTurn, ...] = Field(min_length=1)
    authority_bounds: dict[str, Any] = Field(default_factory=dict, alias="authorityBounds")

    @model_validator(mode="after")
    def unique_turn_ids(self) -> "DialogScenario":
        ids = [turn.turn_id or str(i) for i, turn in enumerate(self.turns, 1)]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate effective turn ID")
        return self


class DialogTurnRecord(EvalModel):
    stage: Literal["GENERATE", "PLAN_ONLY"]
    observed: dict[str, Any]
    context_before: ConversationContext
    context_after: ConversationContext
    grounded: bool = False
    expectation_matched: bool | None = None


class DialogReport(EvalModel):
    passed: bool
    turns: tuple[DialogTurnRecord, ...]
    context: ConversationContext
    error: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def generation_turns(self) -> int:
        """Requested GENERATE-stage attempts, including failures before provider dispatch."""
        return sum(t.stage == "GENERATE" for t in self.turns)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def plan_only_turns(self) -> int:
        return sum(t.stage == "PLAN_ONLY" for t in self.turns)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def grounded_generation_turns(self) -> int:
        return sum(t.grounded for t in self.turns if t.stage == "GENERATE")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def outcome(self) -> Literal["GENERATED", "PLAN_ONLY", "ERROR"]:
        if not self.passed:
            return "ERROR"
        return "GENERATED" if self.generation_turns else "PLAN_ONLY"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def exit_code(self) -> int:
        return 0 if self.passed else 1


class RuntimeDialogRunner:
    """Each turn gets a harness-owned runtime with current immutable snapshot versions.

    Topic shift or watermark change clears active need/results/shown IDs. Confirmed
    audit summaries remain bounded; original authority bounds are copied unchanged.
    Only successful generated proposals advance confirmed state. Planning does not.
    Bounds protect this evaluator, not production/BE clarification loop behavior.
    """

    def __init__(
        self,
        runtime_factory: Callable[[], AbstractContextManager[E2ERunner]],
        *,
        catalog: tuple[CatalogEntry, ...] = (),
        max_turns: int = 8,
        max_clarifications: int = 3,
    ) -> None:
        if max_turns < 1 or max_clarifications < 1:
            raise ValueError("Dialog safety bounds must be positive")
        self._factory = runtime_factory
        self._references = ReferenceResolver(catalog=catalog)
        self._max_turns = max_turns
        self._max_clarifications = max_clarifications

    def run(self, scenario: DialogScenario) -> DialogReport:
        context = ConversationContext()
        records: list[DialogTurnRecord] = []
        if len(scenario.turns) > self._max_turns:
            return DialogReport(passed=False, turns=(), context=context, error="TURN_LIMIT")
        versions = None
        clarifications = 0
        error = None
        expectations_match = True
        for index, turn in enumerate(scenario.turns, 1):
            failure_context = context.model_copy(deep=True)
            previous_records = len(records)
            try:
                with self._factory() as runtime:
                    current = runtime.request_versions
                    if current is None:
                        raise ValueError("Explicit snapshot versions required")
                    reset = None
                    if versions is not None and versions != current:
                        reset = "VERSION_CHANGED"
                    elif self._references.detect_topic_shift(turn.query, context):
                        reset = "TOPIC_SHIFT"
                    if reset:
                        context = ConversationContext(
                            recent_turns=context.recent_turns, loop=clarifications
                        )
                    failure_context = context.model_copy(deep=True)
                    if reset == "VERSION_CHANGED":
                        error = "CONTEXT_VERSION_CHANGED"
                        break
                    versions = current
                    before = context.model_copy(deep=True)
                    # Expected values never enter the executable EvaluationCase.
                    case = EvaluationCase(
                        id=f"{scenario.id}-{turn.turn_id or index}",
                        query=turn.query,
                        expected=CaseExpected(),
                        authorityBounds=deepcopy(scenario.authority_bounds),
                    )
                    grounded = False
                    observed: dict[str, Any]
                    if turn.stage == "PLAN_ONLY":
                        plan = runtime.observe_plan(case, conversation_context=context).plan
                        observed = {
                            "route": plan.route,
                            "questionFrame": plan.question_frame.model_dump(
                                mode="json", by_alias=True
                            ),
                            "proposedFilters": plan.proposed_filters.model_dump(
                                mode="json", by_alias=True
                            ),
                            "clarification": plan.clarification.model_dump(by_alias=True)
                            if plan.clarification
                            else None,
                            "grounded": False,
                        }
                    else:
                        result = runtime.run_turn(
                            case,
                            conversation_context=context,
                            recommendation_only=True,
                        )
                        observed = deepcopy(result.observed)
                        grounded = result.passed and observed.get("grounded") is True
                        if not grounded:
                            error = "TURN_EXECUTION_FAILED"
                        else:
                            proposal = ValidatedProposal.model_validate(observed["proposal"])
                            frame = QuestionFrame.model_validate(observed["questionFrame"])
                            filters = HardFilters.model_validate(observed["proposedFilters"])
                            if (
                                proposal.versions != current
                                or not proposal.places
                                or proposal.generation_status != "GENERATED"
                                or proposal.retrieval_status != "COMPLETE"
                                or proposal.failure_stage is not None
                                or frame.operation != "RECOMMEND"
                            ):
                                raise ValueError("Invalid confirmed result")
                            ids = tuple(p.place_id for p in proposal.places)
                            need: dict[str, tuple[str, ...]] = {}
                            # ConfirmedContext.regionCode is scalar: broad authority is not a need.
                            if filters.region_codes and len(filters.region_codes) == 1:
                                need["where"] = filters.region_codes
                            if frame.subject_concept_codes:
                                need["what"] = tuple(v.value for v in frame.subject_concept_codes)
                            context = ConversationContext(
                                need_state=need,
                                last_results=tuple(LastResultPlace(place_id=p) for p in ids),
                                shown_place_ids=tuple(
                                    dict.fromkeys((*context.shown_place_ids, *ids))
                                ),
                                recent_turns=(
                                    *context.recent_turns,
                                    DialogTurnSummary(
                                        turn=index,
                                        operation=frame.operation,
                                        target_places=ids,
                                        slots=need,
                                    ),
                                )[-self._max_turns :],
                                loop=clarifications,
                            )
                    observed["contextReset"] = reset
                    if observed.get("route") == "CLARIFY_OR_SCOPE":
                        clarifications += 1
                        context = context.model_copy(update={"loop": clarifications})
                        if clarifications > self._max_clarifications:
                            error = "CLARIFICATION_LIMIT"
                    # Judge only the completed observation, never the input to execution/state.
                    matched = (
                        _matches(turn.expected, observed) if turn.expected is not None else None
                    )
                    records.append(
                        DialogTurnRecord(
                            stage=turn.stage,
                            observed=observed,
                            context_before=before,
                            context_after=context.model_copy(deep=True),
                            grounded=grounded,
                            expectation_matched=matched,
                        )
                    )
                    if matched is False:
                        expectations_match = False
                    if error:
                        break
            except Exception as exc:
                context = failure_context
                del records[previous_records:]
                error = f"TURN_ERROR:{type(exc).__name__}"
                records.append(DialogTurnRecord(
                    stage=turn.stage, observed={"error": error, "grounded": False},
                    context_before=failure_context, context_after=failure_context,
                ))
                break
        error = error or (None if expectations_match else "EXPECTATION_MISMATCH")
        return DialogReport(
            passed=error is None, turns=tuple(records), context=context, error=error
        )


def _matches(expected: DialogExpectation, observed: dict[str, Any]) -> bool:
    frame = observed.get("questionFrame", {})
    return (
        (expected.route is None or observed.get("route") == expected.route)
        and (expected.operation is None or frame.get("operation") == expected.operation)
        and (expected.targets is None or tuple(frame.get("targetPlaceIds", ())) == expected.targets)
        and (expected.grounded is None or observed.get("grounded") is expected.grounded)
        and (
            expected.result_place_ids is None
            or (
                observed.get("grounded") is True
                and tuple(
                    place["placeId"] for place in observed["proposal"]["places"]
                ) == expected.result_place_ids
            )
        )
        and (
            expected.clarification is None
            or (observed.get("route") == "CLARIFY_OR_SCOPE") == expected.clarification
        )
    )
