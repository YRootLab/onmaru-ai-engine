"""W0 private DTOs. These describe proposals, never public SSE or publication authority."""

from __future__ import annotations

from collections import Counter
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel
from pydantic.config import JsonDict

from .vocabulary import (
    CLARIFICATION_QUESTIONS,
    STAGE_TO_STEP_KEY,
    ClaimKind,
    ClarificationQuestionCode,
    ConceptCode,
    ContextTransition,
    FailureReasonCode,
    FailureStage,
    PlanReasonCode,
    StepKey,
    StepStatus,
)

Identifier = Annotated[
    str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
]
Digest = Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]
RunId = Annotated[
    str, Field(pattern=r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")
]
PositiveInt = Annotated[int, Field(ge=1, strict=True)]
NonnegativeInt = Annotated[int, Field(ge=0, strict=True)]
Ids = Annotated[
    tuple[Identifier, ...], Field(max_length=1000, json_schema_extra={"uniqueItems": True})
]
ReasonCodes = Annotated[
    tuple[PlanReasonCode, ...], Field(max_length=32, json_schema_extra={"uniqueItems": True})
]
PlaceIds = Annotated[
    tuple[Identifier, ...], Field(max_length=5, json_schema_extra={"uniqueItems": True})
]
EntityIds = Annotated[
    tuple[Identifier, ...], Field(max_length=2, json_schema_extra={"uniqueItems": True})
]
Concepts = Annotated[
    tuple[ConceptCode, ...], Field(max_length=4, json_schema_extra={"uniqueItems": True})
]
NegativeConcepts = Annotated[
    tuple[ConceptCode, ...], Field(max_length=2, json_schema_extra={"uniqueItems": True})
]
SemanticQuery = Annotated[str, Field(min_length=1, max_length=240)]
CanonicalField = Literal["PUBLIC_ADDRESS", "REGION_CODE", "CATEGORY_CODE", "PUBLIC_STATUS"]
CanonicalFields = Annotated[
    tuple[CanonicalField, ...], Field(max_length=4, json_schema_extra={"uniqueItems": True})
]
Route = Literal[
    "SQL_ONLY", "LEXICAL_ONLY", "DENSE_ONLY", "HYBRID", "SQL_PLUS_RETRIEVAL", "CLARIFY_OR_SCOPE"
]
RetrievalMode = Literal["NONE", "LEXICAL_ONLY", "DENSE_ONLY", "HYBRID"]
Stage = Literal[
    "PREPARING_INPUT", "RETRIEVING", "SELECTING_EVIDENCE", "GENERATING", "CHECKING_OUTPUT"
]
RetrievalStatus = Literal["NOT_RUN", "COMPLETE", "DEGRADED", "NO_EVIDENCE", "FAILED"]
SlotSource = Literal["USER_EXPLICIT", "USER_ANSWER", "PREVIOUS_TURN", "INFERRED", "DEFAULT"]
SlotStatus = Literal["FILLED", "EMPTY", "AMBIGUOUS", "UNVERIFIABLE"]
FrameInterpretationStatus = Literal[
    "RESOLVED", "PARTIAL", "UNVERIFIABLE", "AMBIGUOUS", "CHITCHAT", "UNSUPPORTED", "INVALID"
]


class ClosedModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        alias_generator=to_camel,
        allow_inf_nan=False,
        populate_by_name=True,
    )

    @field_validator("*")
    @classmethod
    def unique_scalar_arrays(cls, value: object) -> object:
        if (
            isinstance(value, tuple)
            and all(isinstance(item, str) for item in value)
            and len(value) != len(set(value))
        ):
            raise ValueError("array values must be unique")
        return value


class Versions(ClosedModel):
    corpus_revision: Identifier
    config_hash: Digest
    question_dictionary_version: Identifier
    source_revocation_sequence: NonnegativeInt


class RetrievalLimits(ClosedModel):
    bm25_k: Literal[20] = Field(alias="bm25K")
    vector_k: Literal[20] = Field(alias="vectorK")
    rerank_k: Literal[30] = Field(alias="rerankK")
    evidence_k: Literal[12] = Field(alias="evidenceK")
    max_places: Literal[5]


class HardFilters(ClosedModel):
    filter_hash: Digest
    public_only: Literal[True]
    place_ids: Ids | None
    region_codes: Ids | None
    category_codes: Ids | None
    pinned_place_ids: PlaceIds
    excluded_place_ids: Ids

    @field_validator("public_only", mode="before")
    @classmethod
    def actual_public_boolean(cls, value: object) -> object:
        if value is not True:
            raise ValueError("publicOnly must be the boolean true")
        return value

    @model_validator(mode="after")
    def consistent_places(self) -> Self:
        if set(self.pinned_place_ids) & set(self.excluded_place_ids):
            raise ValueError("pinned places cannot be excluded")
        if self.place_ids is not None and not set(self.pinned_place_ids) <= set(self.place_ids):
            raise ValueError("pinned places must be included")
        return self


class ConfirmedContext(ClosedModel):
    region_code: Identifier | None
    pinned_place_ids: PlaceIds
    excluded_place_ids: Ids
    last_confirmed_place_ids: PlaceIds


class AuthorityBounds(ClosedModel):
    filters: HardFilters
    allowed_canonical_fields: CanonicalFields


class DialogTurnSummary(ClosedModel):
    turn: int
    user_query: str | None = None
    operation: str | None = None
    target_places: tuple[str, ...] = ()
    slots: dict[str, tuple[str, ...]] = Field(default_factory=dict)


class LastResultPlace(ClosedModel):
    place_id: str
    name: str | None = None
    region_code: str | None = None
    category_code: str | None = None


class ConversationContext(ClosedModel):
    need_state: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    recent_turns: tuple[DialogTurnSummary, ...] = ()
    last_results: tuple[LastResultPlace, ...] = ()
    shown_place_ids: tuple[str, ...] = ()
    loop: int = 0


class SafeQueryRequest(ClosedModel):
    schema_version: Literal["ai-safe-query.v1"]
    run_id: RunId
    safe_query: SemanticQuery
    confirmed_context: ConfirmedContext
    authority_bounds: AuthorityBounds
    versions: Versions
    limits: RetrievalLimits
    conversation_context: ConversationContext | None = None


class QuestionFrame(ClosedModel):
    operation: Literal["RECOMMEND", "EXPLAIN", "COMPARE", "REFINE"]
    target_place_ids: EntityIds
    subject_concept_codes: Concepts


class SlotValue(ClosedModel):
    name: str
    values: tuple[str, ...] = ()
    raw_text: str | None = None
    source: SlotSource = "USER_EXPLICIT"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    status: SlotStatus = "FILLED"


class QueryFrame(ClosedModel):
    schema_version: Literal["ai-query-frame.v1"] = "ai-query-frame.v1"
    status: FrameInterpretationStatus = "RESOLVED"
    slots: dict[str, SlotValue]

    def get_slot(self, name: str) -> SlotValue | None:
        return self.slots.get(name)

    def to_hard_filters(self, base_filters: HardFilters | None = None) -> HardFilters:
        """Derive hard filters from frame.

        INFERRED values are strictly excluded from hard filters.
        """
        allowed_sources = {"USER_EXPLICIT", "USER_ANSWER", "PREVIOUS_TURN"}
        place_ids: list[str] = []
        region_codes: list[str] = []
        category_codes: list[str] = []
        excluded_ids: list[str] = []

        where_slot = self.get_slot("WHERE")
        if where_slot and where_slot.status == "FILLED" and where_slot.source in allowed_sources:
            region_codes.extend(where_slot.values)

        what_slot = self.get_slot("WHAT")
        if what_slot and what_slot.status == "FILLED" and what_slot.source in allowed_sources:
            from onmaru_ai.corpus.categories import APPROVED_CANONICAL_CATEGORIES

            for val in what_slot.values:
                if val.strip().upper() in APPROVED_CANONICAL_CATEGORIES:
                    category_codes.append(val.strip().upper())
                else:
                    place_ids.append(val)

        not_slot = self.get_slot("NOT")
        if not_slot and not_slot.status == "FILLED" and not_slot.source in allowed_sources:
            excluded_ids.extend(not_slot.values)

        existing_excluded = list(base_filters.excluded_place_ids) if base_filters else []
        all_excluded = [*existing_excluded, *excluded_ids]
        base_dump = base_filters.model_dump(by_alias=True) if base_filters else {
            "filterHash": "sha256:" + "0" * 64,
            "publicOnly": True,
            "placeIds": None,
            "regionCodes": None,
            "categoryCodes": None,
            "pinnedPlaceIds": (),
            "excludedPlaceIds": (),
        }
        return HardFilters.model_validate({
            **base_dump,
            "placeIds": (
                tuple(dict.fromkeys(place_ids))
                if place_ids
                else base_dump.get("placeIds")
            ),
            "regionCodes": (
                tuple(dict.fromkeys(region_codes))
                if region_codes
                else base_dump.get("regionCodes")
            ),
            "categoryCodes": (
                tuple(dict.fromkeys(category_codes))
                if category_codes
                else base_dump.get("categoryCodes")
            ),
            "excludedPlaceIds": tuple(dict.fromkeys(all_excluded)),
        })


class RetrievalExpression(ClosedModel):
    positive_concept_codes: Concepts
    negative_concept_codes: NegativeConcepts
    public_entity_ids: EntityIds

    @model_validator(mode="after")
    def noncontradictory(self) -> Self:
        if set(self.positive_concept_codes) & set(self.negative_concept_codes):
            raise ValueError("positive and negative concepts must not overlap")
        return self


class ClarificationOption(ClosedModel):
    id: str
    label: str


class Clarification(ClosedModel):
    model_config = ConfigDict(
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"reason": {"const": reason}}},
                    "then": {"properties": {"questionCode": {"const": question.value}}},
                }
                for reason, question in CLARIFICATION_QUESTIONS.items()
            ]
        }
    )
    reason: Literal[
        "AMBIGUOUS_TARGET", "CONFLICTING_CONDITIONS", "UNSUPPORTED_SCOPE", "SEMANTIC_LOSS"
    ]
    question_code: ClarificationQuestionCode
    slot: str | None = None
    preface: str | None = None
    question: str | None = None
    options: tuple[ClarificationOption, ...] = ()
    allow_free_text: bool = True
    allow_skip: bool = True
    round: int = 1
    max_rounds: int = 3

    @model_validator(mode="after")
    def matching_question_code(self) -> Self:
        if self.question_code != CLARIFICATION_QUESTIONS[self.reason]:
            raise ValueError("clarification reason and questionCode must match")
        return self


def route_schema() -> JsonDict:
    """Express route/mode and non-executable clarification in shared JSON Schema too."""
    specifications: list[tuple[str, JsonDict]] = [
        (
            "SQL_ONLY",
            {
                "retrievalMode": {"const": "NONE"},
                "semanticQuery": {"type": "null"},
                "clarification": {"type": "null"},
                "requestedCanonicalFields": {"minItems": 1},
            },
        ),
        (
            "LEXICAL_ONLY",
            {
                "retrievalMode": {"const": "LEXICAL_ONLY"},
                "semanticQuery": {"type": "string"},
                "clarification": {"type": "null"},
                "requestedCanonicalFields": {"maxItems": 0},
            },
        ),
        (
            "DENSE_ONLY",
            {
                "retrievalMode": {"const": "DENSE_ONLY"},
                "semanticQuery": {"type": "string"},
                "clarification": {"type": "null"},
                "requestedCanonicalFields": {"maxItems": 0},
            },
        ),
        (
            "HYBRID",
            {
                "retrievalMode": {"const": "HYBRID"},
                "semanticQuery": {"type": "string"},
                "clarification": {"type": "null"},
                "requestedCanonicalFields": {"maxItems": 0},
            },
        ),
        (
            "SQL_PLUS_RETRIEVAL",
            {
                "retrievalMode": {"enum": ["LEXICAL_ONLY", "DENSE_ONLY", "HYBRID"]},
                "semanticQuery": {"type": "string"},
                "clarification": {"type": "null"},
                "requestedCanonicalFields": {"minItems": 1},
            },
        ),
        (
            "CLARIFY_OR_SCOPE",
            {
                "retrievalMode": {"const": "NONE"},
                "semanticQuery": {"type": "null"},
                "clarification": {"type": "object"},
                "requestedCanonicalFields": {"maxItems": 0},
            },
        ),
    ]
    return {
        "allOf": [
            {"if": {"properties": {"route": {"const": route}}}, "then": {"properties": props}}
            for route, props in specifications
        ]
    }


class StepSummaryVersions(ClosedModel):
    image_tag: str | None = None
    prompt_version: str | None = None
    corpus_revision: str | None = None


class StepSummary(ClosedModel):
    interpretation_status: str | None = None
    filled_slots: tuple[str, ...] = ()
    llm_used: bool = False
    llm_fallback: bool = False
    decision: Literal["ASK", "ANSWER"] | None = None
    decision_reason: str | None = None
    candidate_counts: dict[str, int] = Field(default_factory=dict)
    evidence_passed_count: int = 0
    evidence_dropped_counts: dict[str, int] = Field(default_factory=dict)
    generated: bool = False
    generation_skip_reason: str | None = None
    latencies_ms: dict[str, float] = Field(default_factory=dict)
    versions: StepSummaryVersions | None = None


PlanToolName = Literal[
    "resolve_place",
    "search_places",
    "similar_places",
    "nearby",
    "get_place_facts",
]


class PlanStep(ClosedModel):
    step_id: Annotated[str, Field(pattern=r"^step-[0-9]+$")]
    tool: PlanToolName
    arguments: dict[str, Any] = Field(default_factory=dict)
    filter_hash: Digest | None = None
    depends_on: tuple[str, ...] = ()
    max_candidates: Annotated[int, Field(ge=1, le=50)] = 30


class PlanProposal(ClosedModel):
    model_config = ConfigDict(json_schema_extra=route_schema())
    schema_version: Literal["ai-plan-proposal.v1"]
    plan_version: Literal["ai-query-plan.v1"]
    run_id: RunId
    route: Route
    retrieval_mode: RetrievalMode
    reason_codes: Annotated[ReasonCodes, Field(min_length=1)]
    question_frame: QuestionFrame
    retrieval_expression: RetrievalExpression
    requested_canonical_fields: CanonicalFields
    proposed_filters: HardFilters
    semantic_query: SemanticQuery | None
    versions: Versions
    limits: RetrievalLimits
    clarification: Clarification | None
    plan_hash: Digest
    steps: tuple[PlanStep, ...] | None = None
    step_summary: StepSummary | None = None
    failure_code: FailureReasonCode | None = None
    context_transition: ContextTransition | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @model_validator(mode="after")
    def validate_steps_bounds(self) -> Self:
        if self.steps is not None:
            if len(self.steps) > 4:
                raise ValueError("Plan exceeds maximum step limit: max 4 steps allowed")
            seen_ids: set[str] = set()
            for step in self.steps:
                if step.step_id in seen_ids:
                    raise ValueError(f"Duplicate stepId: {step.step_id}")
                for dep in step.depends_on:
                    if dep not in seen_ids:
                        raise ValueError(f"Invalid dependency '{dep}' in step '{step.step_id}'")
                seen_ids.add(step.step_id)
        return self

    @model_validator(mode="after")
    def consistent_route(self) -> Self:
        expected = {
            "SQL_ONLY": "NONE",
            "CLARIFY_OR_SCOPE": "NONE",
            "LEXICAL_ONLY": "LEXICAL_ONLY",
            "DENSE_ONLY": "DENSE_ONLY",
            "HYBRID": "HYBRID",
        }
        if self.route == "SQL_PLUS_RETRIEVAL":
            valid_mode = self.retrieval_mode != "NONE"
        else:
            valid_mode = self.retrieval_mode == expected[self.route]
        sql = self.route in ("SQL_ONLY", "SQL_PLUS_RETRIEVAL")
        clarify = self.route == "CLARIFY_OR_SCOPE"
        if self.context_transition is not None and (
            clarify
            or self.failure_code is not None
            or (self.step_summary is not None and self.step_summary.decision == "ASK")
        ):
            raise ValueError("context transition requires a successful answer plan")
        if (
            not valid_mode
            or bool(self.requested_canonical_fields) != sql
            or (self.semantic_query is not None) != (self.retrieval_mode != "NONE")
            or (self.clarification is not None) != clarify
        ):
            raise ValueError("route, mode, fields, semantic query and clarification must agree")
        return self

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        d = super().model_dump(*args, **kwargs)
        for key in ("stepSummary", "step_summary", "failureCode", "failure_code", "steps"):
            if d.get(key) is None:
                d.pop(key, None)
        return d


class ApprovedQueryPlan(ClosedModel):
    schema_version: Literal["ai-approved-plan.v1"]
    plan_version: Literal["ai-query-plan.v1"]
    run_id: RunId
    approved_plan_hash: Digest
    approved_route: Route
    approved_retrieval_mode: RetrievalMode
    approved_filters: HardFilters
    approved_canonical_fields: CanonicalFields
    semantic_query: SemanticQuery | None
    versions: Versions
    query_grant_id: Identifier | None
    steps: tuple[PlanStep, ...] | None = None

    @model_validator(mode="after")
    def validate_steps_bounds(self) -> Self:
        if self.steps is not None:
            if len(self.steps) > 4:
                raise ValueError("Plan exceeds maximum step limit: max 4 steps allowed")
            seen_ids: set[str] = set()
            for step in self.steps:
                if step.step_id in seen_ids:
                    raise ValueError(f"Duplicate stepId: {step.step_id}")
                for dep in step.depends_on:
                    if dep not in seen_ids:
                        raise ValueError(f"Invalid dependency '{dep}' in step '{step.step_id}'")
                seen_ids.add(step.step_id)
        return self

    @model_validator(mode="after")
    def grant_only_for_sql(self) -> Self:
        if (self.query_grant_id is not None) != (
            self.approved_route in ("SQL_ONLY", "SQL_PLUS_RETRIEVAL")
        ):
            raise ValueError("SQL routes require a grant; other routes forbid one")
        return self

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        d = super().model_dump(*args, **kwargs)
        for key in ("steps",):
            if d.get(key) is None:
                d.pop(key, None)
        return d


class RunArtifact(ClosedModel):
    run_id: RunId
    plan_hash: Digest
    versions: Versions


class SourceRevision(ClosedModel):
    source_id: Identifier
    source_revision: Identifier


class Candidate(SourceRevision):
    chunk_id: Identifier
    place_id: Identifier
    rank: PositiveInt
    score: Annotated[float, Field(strict=True)]
    exclusion_reason: (
        Literal["NOT_PUBLIC", "EXCLUDED", "FILTER_MISMATCH", "SOURCE_REVOKED", "REVISION_MISMATCH"]
        | None
    )


class CandidateSet(RunArtifact):
    schema_version: Literal["ai-candidate-set.v1"]
    stage: Literal["LEXICAL", "DENSE", "FUSION", "RERANK"]
    candidates: Annotated[tuple[Candidate, ...], Field(max_length=40)]
    retrieval_status: RetrievalStatus
    latency_ms: NonnegativeInt

    @model_validator(mode="after")
    def unique_candidates(self) -> Self:
        if len({item.chunk_id for item in self.candidates}) != len(self.candidates):
            raise ValueError("candidate chunk IDs must be unique")
        cap = 20 if self.stage in ("LEXICAL", "DENSE") else 30
        if len(self.candidates) > cap:
            raise ValueError("candidate stage limit exceeded")
        return self


class Evidence(SourceRevision):
    evidence_id: Identifier
    chunk_id: Identifier
    place_id: Identifier
    start_offset: NonnegativeInt
    end_offset: PositiveInt
    tier: Literal["A", "B", "C"] = "C"

    @model_validator(mode="after")
    def ordered_offsets(self) -> Self:
        if self.end_offset <= self.start_offset:
            raise ValueError("source span must be nonempty")
        return self


class EvidenceSet(RunArtifact):
    schema_version: Literal["ai-evidence-set.v1"]
    allowed_place_ids: PlaceIds
    evidence: Annotated[tuple[Evidence, ...], Field(max_length=12)]

    @model_validator(mode="after")
    def bounded_unique_evidence(self) -> Self:
        if len({item.evidence_id for item in self.evidence}) != len(self.evidence):
            raise ValueError("evidence IDs must be unique")
        if len({item.chunk_id for item in self.evidence}) != len(self.evidence):
            raise ValueError("evidence chunk IDs must be unique")
        if any(count > 2 for count in Counter(item.place_id for item in self.evidence).values()):
            raise ValueError("at most two evidence chunks per place")
        if {item.place_id for item in self.evidence} != set(self.allowed_place_ids):
            raise ValueError("evidence places must equal allowed places")
        return self


SupportType = Literal[
    "CANONICAL_VALUE",
    "HISTORICAL_FACT",
    "VERIFIED_RELATION",
    "CONDITIONAL_PREFERENCE",
    "INTERPRETATION",
]
UnverifiedConditionsStatus = Literal["NOT_REPORTED", "REPORTED"]


class Claim(ClosedModel):
    claim_id: Identifier
    text: Annotated[str, Field(min_length=1, max_length=1000)]
    kind: ClaimKind
    evidence_ids: Annotated[
        tuple[Identifier, ...],
        Field(min_length=1, max_length=3, json_schema_extra={"uniqueItems": True}),
    ]
    tier: Literal["A", "B", "C"] = "C"
    support_type: SupportType | None = None

    @model_validator(mode="after")
    def tier_allows_support_type(self) -> Self:
        if self.support_type is None:
            return self
        if self.tier == "A":
            if self.kind != "FACT" or self.support_type != "CANONICAL_VALUE":
                raise ValueError("tier A only allows FACT with CANONICAL_VALUE support_type")
        elif self.tier == "B" and self.support_type in ("HISTORICAL_FACT", "VERIFIED_RELATION"):
            raise ValueError("tier B forbids HISTORICAL_FACT and VERIFIED_RELATION")
        return self


class PlaceClaims(ClosedModel):
    place_id: Identifier
    reason_claims: Annotated[tuple[Claim, ...], Field(min_length=1, max_length=12)]


class ValidatedProposal(RunArtifact):
    schema_version: Literal["ai-validated-proposal.v1"]
    candidate_place_ids: PlaceIds
    places: Annotated[tuple[PlaceClaims, ...], Field(max_length=5)]
    summary_claims: Annotated[tuple[Claim, ...], Field(max_length=12)]
    retrieval_status: RetrievalStatus
    generation_status: Literal["NOT_RUN", "GENERATED", "REJECTED", "FAILED"]
    failure_stage: FailureStage | None
    unverified_conditions_status: UnverifiedConditionsStatus | None = None
    unverified_conditions: (
        Annotated[
            tuple[Annotated[str, Field(min_length=1, max_length=200)], ...],
            Field(max_length=20),
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def valid_unverified_conditions_report(self) -> Self:
        if (
            self.unverified_conditions_status == "NOT_REPORTED"
            and self.unverified_conditions is not None
        ):
            raise ValueError("NOT_REPORTED cannot include unverified_conditions")
        if self.unverified_conditions_status == "REPORTED" and self.unverified_conditions is None:
            raise ValueError("REPORTED requires unverified_conditions list")
        if self.unverified_conditions_status is None and self.unverified_conditions is not None:
            raise ValueError(
                "unverified_conditions requires unverified_conditions_status='REPORTED'"
            )
        return self

    @model_validator(mode="after")
    def unique_claims_and_places(self) -> Self:
        ids = [place.place_id for place in self.places]
        if len(set(ids)) != len(ids) or tuple(ids) != self.candidate_place_ids:
            raise ValueError("place IDs must uniquely match the candidate order")
        claims = [claim.claim_id for place in self.places for claim in place.reason_claims]
        claims.extend(claim.claim_id for claim in self.summary_claims)
        if len(set(claims)) != len(claims):
            raise ValueError("claim IDs must be unique")
        return self


class ProgressEvent(ClosedModel):
    schema_version: Literal["internal.ai.progress.v1", "ai-progress.v1"]
    run_id: RunId
    plan_hash: Digest
    ordinal: PositiveInt
    stage: Stage
    step_key: StepKey | None = Field(default=None)
    status: StepStatus | None = Field(default=None)
    count: NonnegativeInt | None = Field(default=None)

    @model_validator(mode="before")
    @classmethod
    def populate_step_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            copy_data = dict(data)
            stage = copy_data.get("stage")
            if stage and "stepKey" not in copy_data and "step_key" not in copy_data:
                copy_data["stepKey"] = STAGE_TO_STEP_KEY.get(str(stage), StepKey.UNDERSTAND)
            if "status" not in copy_data:
                copy_data["status"] = "STARTED"
            if "count" not in copy_data:
                copy_data["count"] = None
            return copy_data
        return data

    @model_validator(mode="after")
    def validate_count_rules(self) -> Self:
        if (self.step_key == "SEARCH" and self.status == "DONE") or (
            self.step_key == "SELECT" and self.status == "DONE"
        ):
            pass
        else:
            if self.count is not None:
                object.__setattr__(self, "count", None)
        return self

