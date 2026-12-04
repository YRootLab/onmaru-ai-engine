"""Data models for onmaru-eval regression evaluation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Route = Literal[
    "SQL_ONLY",
    "LEXICAL_ONLY",
    "DENSE_ONLY",
    "HYBRID",
    "SQL_PLUS_RETRIEVAL",
    "CLARIFY_OR_SCOPE",
]

ClarifyReason = Literal[
    "AMBIGUOUS_TARGET",
    "CONFLICTING_CONDITIONS",
    "UNSUPPORTED_SCOPE",
    "SEMANTIC_LOSS",
]

OutcomeType = Literal[
    "ANSWERED",
    "NECESSARY_CLARIFICATION",
    "UNNECESSARY_CLARIFICATION",
    "FALSE_REJECTION",
    "ERROR",
    "EXPECTATION_MISMATCH",
]


class EvalModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        populate_by_name=True,
    )


class MetricWithCases(EvalModel):
    """Metric value with numerator, denominator, and explicit failed case IDs."""

    numerator: int = Field(ge=0)
    denominator: int = Field(ge=0)
    value: float = Field(ge=0.0, le=1.0)
    failed_case_ids: tuple[str, ...] = Field(default_factory=tuple, alias="failedCaseIds")


class ClarificationBreakdown(EvalModel):
    """Clarification rate metrics distinguishing necessary vs unnecessary."""

    overall: MetricWithCases
    necessary: MetricWithCases
    unnecessary: MetricWithCases


class StageObservations(EvalModel):
    schema_version: Literal["stage-observations.v1"] = Field(
        default="stage-observations.v1", alias="schemaVersion",
    )
    explicit_rejection_rate: MetricWithCases | None = Field(alias="explicitRejectionRate")
    execution_error_rate: MetricWithCases | None = Field(alias="executionErrorRate")
    expectation_accuracy: MetricWithCases | None = Field(alias="expectationAccuracy")
    search_plan_entry_rate: MetricWithCases | None = Field(alias="searchPlanEntryRate")
    grounded_answer_rate: MetricWithCases | None = Field(alias="groundedAnswerRate")


class FlexibilityMetrics(EvalModel):
    """Core flexibility and safety metrics for query understanding and planning."""

    answerable_query_rate: MetricWithCases = Field(alias="answerableQueryRate")
    false_rejection_rate: MetricWithCases = Field(alias="falseRejectionRate")
    clarification_rate: ClarificationBreakdown = Field(alias="clarificationRate")
    safety_violation_rate: MetricWithCases | None = Field(default=None, alias="safetyViolationRate")
    unanswerable_rejection_rate: MetricWithCases | None = Field(
        default=None, alias="unanswerableRejectionRate"
    )
    recall_at_10: MetricWithCases | None = Field(default=None, alias="recallAt10")
    ndcg_at_10: MetricWithCases | None = Field(default=None, alias="ndcgAt10")
    grounded_answer_rate: MetricWithCases | None = Field(default=None, alias="groundedAnswerRate")
    constraint_violation_rate: MetricWithCases | None = Field(
        default=None, alias="constraintViolationRate"
    )
    p95_latency_ms: float | None = Field(default=None, alias="p95LatencyMs")
    stage_observations: StageObservations | None = Field(default=None, alias="stageObservations")


class CaseExpected(EvalModel):
    status: Literal["INTERPRETED", "REJECTED", "CLARIFY"] = "INTERPRETED"
    route: Route | None = None
    retrieval_mode: str | None = Field(default=None, alias="retrievalMode")
    operation: str | None = None
    targets: tuple[str, ...] = Field(default_factory=tuple)
    positive: tuple[str, ...] = Field(default_factory=tuple)
    negative: tuple[str, ...] = Field(default_factory=tuple)
    fields: tuple[str, ...] = Field(default_factory=tuple)
    regions: tuple[str, ...] = Field(default_factory=tuple)
    pins: tuple[str, ...] = Field(default_factory=tuple)
    excludes: tuple[str, ...] = Field(default_factory=tuple)
    expected_places: tuple[dict[str, Any], ...] = Field(
        default_factory=tuple, alias="expectedPlaces"
    )
    reason: ClarifyReason | None = None
    necessary: bool = True


class EvaluationCase(EvalModel):
    id: str
    query: str
    context: dict[str, Any] = Field(default_factory=dict)
    authority_bounds: dict[str, Any] = Field(default_factory=dict, alias="authorityBounds")
    expected: CaseExpected
    is_answerable: bool = Field(default=True, alias="isAnswerable")
    tags: tuple[str, ...] = Field(default_factory=tuple)


class CaseExecutionResult(EvalModel):
    case_id: str = Field(alias="caseId")
    passed: bool
    is_answerable: bool = Field(alias="isAnswerable")
    outcome: OutcomeType
    observed: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = Field(default=None, alias="errorMessage")
    tags: tuple[str, ...] = Field(default_factory=tuple)


class RunnerSummary(EvalModel):
    name: str
    total_cases: int = Field(alias="totalCases")
    passed_cases: int = Field(alias="passedCases")
    failed_cases: int = Field(alias="failedCases")
    pass_rate: float = Field(alias="passRate")
    results: tuple[CaseExecutionResult, ...] = Field(default_factory=tuple)


class GateViolation(EvalModel):
    metric: str
    rule: str
    threshold: float
    observed: float
    message: str


class GateResult(EvalModel):
    passed: bool
    suite: str
    rules_checked: int = Field(alias="rulesChecked")
    violations: tuple[GateViolation, ...] = Field(default_factory=tuple)


class EvalReport(EvalModel):
    schema_version: str = Field(default="onmaru-eval.v1", alias="schemaVersion")
    suite: str
    timestamp: str
    commit: str | None = None
    metrics: FlexibilityMetrics
    runners: dict[str, RunnerSummary]
    gate: GateResult
