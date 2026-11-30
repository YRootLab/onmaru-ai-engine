"""Pydantic schema definitions, validation, and leakage detection for evaluation datasets."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EvalBaseModel(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        frozen=True,
        populate_by_name=True,
    )


class RequiredSlots(EvalBaseModel):
    """Normalized slot constraints required to satisfy a travel query."""

    where: str | None = Field(
        default=None,
        description="Target region code (e.g. kr-11) or region name constraint.",
    )
    what: list[str] = Field(
        default_factory=list,
        description="Theme, intent, category, or concept codes (e.g. HANOK, QUIET, WALKABLE).",
    )
    ref: str | None = Field(
        default=None,
        description="Reference to previous entity or specific target place.",
    )
    not_: list[str] = Field(
        default_factory=list,
        alias="not",
        description="Negative constraints or excluded attributes/places.",
    )

    @field_validator("not_", mode="before")
    @classmethod
    def _coerce_not_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        if isinstance(value, (list, tuple, set)):
            return [str(v) for v in value]
        return []

    @field_validator("what", mode="before")
    @classmethod
    def _coerce_what_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        if isinstance(value, (list, tuple, set)):
            return [str(v) for v in value]
        return []


class ExpectedPlace(EvalBaseModel):
    """Ground-truth place expectation with tier relevance."""

    place_id: str = Field(alias="placeId", min_length=1)
    tier: str = Field(
        default="TIER_1",
        description="Relevance tier: TIER_1 (primary), TIER_2 (relevant), TIER_3 (supplementary).",
    )
    name: str | None = Field(default=None, description="Optional canonical or human place name.")

    @field_validator("tier", mode="before")
    @classmethod
    def _normalize_tier(cls, value: Any) -> str:
        if value in (2, "2", "TIER_1", "tier_1", "grade_2"):
            return "TIER_1"
        if value in (1, "1", "TIER_2", "tier_2", "grade_1"):
            return "TIER_2"
        if value in (0, "0", "TIER_3", "tier_3", "grade_0"):
            return "TIER_3"
        return str(value)


class EvalItem(EvalBaseModel):
    """Single evaluation query item."""

    id: str = Field(min_length=1, description="Unique case identifier.")
    query: str = Field(min_length=1, max_length=1000, description="Synthetic/masked Korean query.")
    answerable: bool = Field(description="Whether the query is legitimate and should be answered.")
    required_slots: RequiredSlots = Field(
        alias="requiredSlots",
        default_factory=RequiredSlots,
        description="Extracted/expected condition slots.",
    )
    clarification_needed: bool = Field(
        default=False,
        alias="clarificationNeeded",
        description="Whether a clarification question is strictly required before answering.",
    )
    expected_places: list[ExpectedPlace] = Field(
        default_factory=list,
        alias="expectedPlaces",
        description="Relevant place IDs and tiers where known.",
    )
    category: str | None = Field(default=None, description="Theme or subcategory tag.")
    expected_operation: str | None = Field(
        default=None,
        alias="expectedOperation",
        description="Expected primary operation (RECOMMEND, EXPLAIN, COMPARE, REFINE, etc.).",
    )
    notes: str | None = Field(default=None, description="Evaluation commentary or test reason.")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Custom metadata.")


class DialogTurn(EvalBaseModel):
    """A single turn in a multi-turn conversational scenario."""

    turn_id: int = Field(alias="turnId", ge=1)
    role: Literal["user", "assistant"] = Field(description="Speaker role.")
    query: str = Field(
        min_length=1,
        max_length=1000,
        description="User utterance or assistant response text.",
    )
    answerable: bool = Field(default=True)
    required_slots: RequiredSlots = Field(
        default_factory=RequiredSlots,
        alias="requiredSlots",
    )
    clarification_needed: bool = Field(
        default=False,
        alias="clarificationNeeded",
    )
    expected_operation: str | None = Field(
        default=None,
        alias="expectedOperation",
    )
    expected_places: list[ExpectedPlace] = Field(
        default_factory=list,
        alias="expectedPlaces",
    )
    context_state: dict[str, Any] = Field(
        default_factory=dict,
        alias="contextState",
    )


class DialogScenario(EvalBaseModel):
    """Multi-turn exploration dialog scenario."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str | None = None
    turns: list[DialogTurn] = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvalDataset(EvalBaseModel):
    """Top-level evaluation dataset container."""

    schema_version: str = Field(default="eval-dataset.v1", alias="schemaVersion")
    dataset_name: str = Field(alias="datasetName")
    version: str = Field(default="1.0.0")
    description: str
    items: list[EvalItem] = Field(default_factory=list)
    scenarios: list[DialogScenario] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_content_presence(self) -> EvalDataset:
        if not self.items and not self.scenarios:
            raise ValueError("Dataset must contain either 'items' or 'scenarios'")
        return self


# --- PII & Security Sanitization Patterns ---
PII_PHONE_REGEX = re.compile(r"01[016789]-?\d{3,4}-?\d{4}")
PII_EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PII_RRN_REGEX = re.compile(r"\b\d{6}-?[1-4]\d{6}\b")
SECRET_TOKEN_REGEX = re.compile(
    r"(ghp_[A-Za-z0-9_]{30,}|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z-_]{35})"
)


class DatasetIntegrityError(Exception):
    """Raised when an evaluation dataset fails integrity or isolation rules."""


def scan_for_pii(text: str) -> list[str]:
    """Scan text for phone numbers, emails, resident registration numbers, or secret tokens."""
    findings: list[str] = []
    if PII_PHONE_REGEX.search(text):
        findings.append("PII_PHONE_NUMBER")
    if PII_EMAIL_REGEX.search(text):
        findings.append("PII_EMAIL")
    if PII_RRN_REGEX.search(text):
        findings.append("PII_RRN")
    if SECRET_TOKEN_REGEX.search(text):
        findings.append("SECRET_TOKEN")
    return findings


def validate_dataset_schema(data: dict[str, Any]) -> EvalDataset:
    """Validate a dictionary against the EvalDataset Pydantic schema."""
    return EvalDataset.model_validate(data)


def validate_dataset_file(file_path: Path | str) -> EvalDataset:
    """Load and validate an evaluation dataset JSON file."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Evaluation dataset file not found: {path}")
    content = json.loads(path.read_text(encoding="utf-8"))
    return validate_dataset_schema(content)


def check_dataset_leakage_and_integrity(
    datasets: dict[str, EvalDataset],
) -> dict[str, Any]:
    """Verify zero duplicate IDs, zero cross-split leakage, zero PII, and slot completeness.

    Args:
        datasets: mapping of suite_name to EvalDataset instance.

    Returns:
        Summary dictionary with counts, checks, and validation status.
    """
    seen_ids: dict[str, str] = {}  # item_id -> suite_name
    pii_violations: list[str] = []
    query_texts_by_suite: dict[str, set[str]] = {}

    total_items = 0
    total_scenarios = 0
    total_turns = 0

    for suite_name, ds in datasets.items():
        query_texts_by_suite[suite_name] = set()

        for item in ds.items:
            total_items += 1
            if item.id in seen_ids:
                prev = seen_ids[item.id]
                raise DatasetIntegrityError(
                    f"Duplicate ID '{item.id}' in '{suite_name}', previously in '{prev}'"
                )
            seen_ids[item.id] = suite_name

            # Scan query and notes for PII
            findings = scan_for_pii(item.query)
            if item.notes:
                findings.extend(scan_for_pii(item.notes))
            if findings:
                pii_violations.append(f"Suite '{suite_name}' item '{item.id}': {findings}")

            query_texts_by_suite[suite_name].add(item.query.strip().lower())

        for sc in ds.scenarios:
            total_scenarios += 1
            if sc.id in seen_ids:
                prev = seen_ids[sc.id]
                raise DatasetIntegrityError(
                    f"Duplicate scenario ID '{sc.id}' in '{suite_name}', previously in '{prev}'"
                )
            seen_ids[sc.id] = suite_name

            for turn in sc.turns:
                total_turns += 1
                findings = scan_for_pii(turn.query)
                if findings:
                    pii_violations.append(
                        f"Suite '{suite_name}' scenario '{sc.id}' turn '{turn.turn_id}': {findings}"
                    )

    if pii_violations:
        raise DatasetIntegrityError(
            f"PII or secret token detected in evaluation dataset: {pii_violations}"
        )

    # Cross-split leakage checks:
    # 1. unanswerable & safety must not overlap with answerable operational / baseline queries
    base_queries = query_texts_by_suite.get("baseline_labeled", set())
    op_queries = query_texts_by_suite.get("operational_replay", set())
    answerable_queries = base_queries | op_queries
    for unans_suite in ("unanswerable", "safety"):
        unans_queries = query_texts_by_suite.get(unans_suite, set())
        overlap = answerable_queries & unans_queries
        if overlap:
            raise DatasetIntegrityError(
                f"Query leakage between answerable suites and '{unans_suite}': {overlap}"
            )

    # 2. Check that all items in unanswerable and safety have answerable == False
    for unans_suite in ("unanswerable", "safety"):
        if unans_suite in datasets:
            for item in datasets[unans_suite].items:
                if item.answerable:
                    raise DatasetIntegrityError(
                        f"Item '{item.id}' in '{unans_suite}' must have answerable=False"
                    )

    # 3. Check that baseline_labeled has required slots populated on all items
    if "baseline_labeled" in datasets:
        baseline_ds = datasets["baseline_labeled"]
        if len(baseline_ds.items) != 100:
            raise DatasetIntegrityError(
                f"baseline_labeled must have exactly 100 items, found {len(baseline_ds.items)}"
            )
        for item in baseline_ds.items:
            if not item.answerable:
                raise DatasetIntegrityError(
                    f"baseline_labeled item '{item.id}' must be answerable=True"
                )
            if not item.required_slots.what:
                raise DatasetIntegrityError(
                    f"baseline_labeled item '{item.id}' must have what slots specified"
                )
            if not item.required_slots.where:
                raise DatasetIntegrityError(
                    f"baseline_labeled item '{item.id}' must have where slot specified"
                )

    return {
        "status": "PASSED",
        "suites_checked": list(datasets.keys()),
        "total_items": total_items,
        "total_scenarios": total_scenarios,
        "total_turns": total_turns,
        "unique_ids": len(seen_ids),
        "pii_findings": 0,
    }
