"""Versioned AI↔Spring contracts. No public endpoint or SSE implementation."""

from pydantic import BaseModel

from .models import (
    ApprovedQueryPlan,
    CandidateSet,
    EvidenceSet,
    FrameInterpretationStatus,
    HardFilters,
    PlanProposal,
    PlanStep,
    PlanToolName,
    ProgressEvent,
    QueryFrame,
    SafeQueryRequest,
    SlotSource,
    SlotStatus,
    SlotValue,
    SourceRevision,
    StepSummary,
    StepSummaryVersions,
    ValidatedProposal,
    Versions,
)
from .validation import (
    ContractViolation,
    compute_plan_hash,
    validate_approval,
    validate_artifact,
    validate_plan,
)
from .vocabulary import (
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

CONTRACT_MODELS: dict[str, type[BaseModel]] = {
    model.__name__: model
    for model in (
        SafeQueryRequest,
        PlanProposal,
        ApprovedQueryPlan,
        CandidateSet,
        EvidenceSet,
        ValidatedProposal,
        ProgressEvent,
    )
}

__all__ = [
    "ClaimKind",
    "ClarificationQuestionCode",
    "ConceptCode",
    "ContextTransition",
    "FailureReasonCode",
    "FailureStage",
    "PlanReasonCode",
    "STAGE_TO_STEP_KEY",
    "StepKey",
    "StepStatus",
    "CONTRACT_MODELS",
    "ApprovedQueryPlan",
    "CandidateSet",
    "ContractViolation",
    "EvidenceSet",
    "FrameInterpretationStatus",
    "HardFilters",
    "PlanProposal",
    "PlanStep",
    "PlanToolName",
    "ProgressEvent",
    "QueryFrame",
    "SafeQueryRequest",
    "SlotSource",
    "SlotStatus",
    "SlotValue",
    "SourceRevision",
    "StepSummary",
    "StepSummaryVersions",
    "ValidatedProposal",
    "Versions",
    "compute_plan_hash",
    "validate_approval",
    "validate_artifact",
    "validate_plan",
]
