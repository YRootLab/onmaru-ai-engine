"""Whole public-A2 accounting over harness-owned disposable snapshots, offline only."""

import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any

from onmaru_ai.contracts import ApprovedQueryPlan
from onmaru_ai.generation import GenerationInput
from onmaru_ai.query.dictionary import CatalogEntry
from onmaru_ai.retrieval.hybrid import HybridRetrievalCoordinator
from onmaru_ai.storage.models import text_hash
from onmaru_ai.storage.postgres import CorpusSnapshot
from onmaru_eval.database import SnapshotGenerationLoader
from onmaru_eval.dialog_runtime import RuntimeDialogRunner
from onmaru_eval.llm.recorder import LLMRecorder
from onmaru_eval.llm.transport import CassetteGeminiTransport
from onmaru_eval.models import EvaluationCase
from onmaru_eval.routed_database import RoutedSnapshotGenerationLoader
from onmaru_eval.runners.e2e import E2ERunner
from onmaru_eval.whole_corpus import PublicA2, _hash, _read


def _digest(value: Any) -> str:
    return _hash(json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
    ).encode("utf-8"))


def _stable(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _stable(item) for key, item in value.items() if key != "latencyMs"}
    if isinstance(value, (tuple, list)):
        return [_stable(item) for item in value]
    return value


class CorpusRuntimeChanged(ValueError):
    """Safe diagnostic for a changed runtime within one fixed inventory execution."""


def _error_code(exc: Exception) -> str:
    return "CORPUS_RUNTIME_PROVENANCE_CHANGED" if isinstance(exc, CorpusRuntimeChanged) else (
        type(exc).__name__
    )


class SnapshotCorpusRuntime:
    """No connection factory or materialized GenerationInput can be supplied here.

    The trusted Python harness owns the snapshot/coordinator/catalog. Fixed public
    vectors are allowed for SQL integration, but are not embedding-quality evidence.
    """

    def __init__(
        self, snapshot: CorpusSnapshot, *, catalog: tuple[CatalogEntry, ...],
        coordinator: HybridRetrievalCoordinator, cassette: Path,
    ) -> None:
        lexical = SnapshotGenerationLoader(snapshot)  # Reject external/default-port databases.
        routed = RoutedSnapshotGenerationLoader(snapshot, coordinator)
        cassette_bytes = _read(cassette)
        row = snapshot.connection.execute(
            "SELECT manifest_hash FROM ai.corpus_revisions WHERE revision_id=%s",
            (snapshot.versions.corpus_revision,),
        ).fetchone()
        if row is None:
            raise ValueError("Missing snapshot manifest")
        documents = snapshot.connection.execute(
            """SELECT source_type, source_id, source_revision, content_hash, normalized_text
                 FROM ai.documents WHERE revision_id=%s ORDER BY document_id""",
            (snapshot.versions.corpus_revision,),
        ).fetchall()
        if not documents or any(
            text_hash(doc["normalized_text"]) != doc["content_hash"] for doc in documents
        ):
            raise ValueError("Missing or corrupt snapshot source bytes")
        facts = snapshot.connection.execute(
            """SELECT fact_id, chunk_id::text, place_id, start_offset, end_offset, fact_text,
                      kind, support_type, time_scope, relation, review_status,
                      approved_by, (approved_at AT TIME ZONE 'UTC')::text AS approved_at
                 FROM ai.reviewed_facts WHERE revision_id=%s ORDER BY fact_id""",
            (snapshot.versions.corpus_revision,),
        ).fetchall()
        self.provenance: dict[str, Any] = {
            "versions": snapshot.versions.model_dump(mode="json", by_alias=True),
            "manifestHash": row["manifest_hash"],
            "embeddingProfile": snapshot.embedding_profile_id,
            "documentCount": len(documents),
            "sourceHashes": [
                {key: value for key, value in doc.items() if key != "normalized_text"}
                for doc in documents
            ],
            "reviewedFactsHash": _digest(facts),
            "reviewedFactsCount": len(facts),
            "catalogHash": _digest([entry.model_dump(mode="json") for entry in catalog]),
            "cassetteHash": _hash(cassette_bytes),
        }
        self.catalog = catalog
        self.traces: list[dict[str, Any]] = []

        def load(case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
            trace: dict[str, Any] = {
                "caseId": case.id, "route": approved.approved_route,
                "planHash": approved.approved_plan_hash,
                "loaderAttempted": True,
                "retrievalAttempted": approved.approved_route in {
                    "LEXICAL_ONLY", "DENSE_ONLY", "HYBRID",
                }, "generationInputBuilt": False,
            }
            self.traces.append(trace)
            try:
                data = (lexical if approved.approved_route == "LEXICAL_ONLY" else routed)(
                    case, approved,
                )
                trace.update({
                    "generationInputBuilt": True,
                    "inputHash": _digest(data.model_dump(mode="json", by_alias=True)),
                    "evidenceIds": [item.evidence_id for item in data.evidence_set.evidence],
                })
                return data
            except Exception as exc:
                trace["error"] = type(exc).__name__
                raise

        # Always PLAYBACK_ONLY, without a live transport or recording factory.
        recorder = LLMRecorder(cassette, mode="PLAYBACK_ONLY")
        self.runner = E2ERunner(
            catalog=catalog, request_versions=snapshot.versions, generation_input_loader=load,
            recorder=recorder, transport=CassetteGeminiTransport(recorder),
        )


def run_public_a2(
    corpus: PublicA2,
    factory: Callable[[], AbstractContextManager[SnapshotCorpusRuntime]],
) -> dict[str, Any]:
    """Attempt all singles/dialogs, explicitly count dependent turns blocked by failure.

    Coverage diagnostics are separate from relevance/quality metrics and the existing
    gates. Return exitCode=1 for *any* missing, failed, or ungrounded eligible case.
    """
    results: dict[str, Any] = {}
    traces: list[dict[str, Any]] = []
    runtime_provenance = None
    catalog: tuple[CatalogEntry, ...] = ()
    failed: set[str] = set()
    dialog_errors: dict[str, str] = {}

    @contextmanager
    def runtime() -> Iterator[E2ERunner]:
        nonlocal runtime_provenance, catalog
        with factory() as current:
            if not isinstance(current, SnapshotCorpusRuntime):
                raise ValueError("Disposable snapshot corpus runtime required")
            if runtime_provenance is None:
                runtime_provenance = current.provenance
                catalog = current.catalog
            elif runtime_provenance != current.provenance:
                raise CorpusRuntimeChanged("Corpus runtime provenance changed")
            try:
                yield current.runner
            finally:
                traces.extend(current.traces)

    for case in corpus.cases:
        try:
            with runtime() as runner:
                result = runner.run_case(case, recommendation_only=True)
            payload = _stable(result.model_dump(mode="json", by_alias=True))
            # Answerable questions explicitly labeled as needing clarification are
            # non-generation cases, not false rejection or grounded successes.
            passed = result.passed
            if case.id in corpus.clarification_ids:
                passed = result.observed.get("route") == "CLARIFY_OR_SCOPE"
            payload["executionPassed"] = passed
            results[case.id] = payload
            if not passed:
                failed.add(case.id)
        except Exception as exc:
            results[case.id] = {"executionPassed": False, "error": _error_code(exc)}
            failed.add(case.id)

    for scenario in corpus.dialogs:
        # Establish catalog via a strict runtime even for a dialog-only corpus.
        try:
            with runtime():
                pass
            report = RuntimeDialogRunner(runtime, catalog=catalog).run(scenario)
            for turn, record in zip(scenario.turns, report.turns, strict=False):
                case_id = f"{scenario.id}-{turn.turn_id}"
                passed = (
                    (record.grounded if turn.stage == "GENERATE" else True)
                    and record.expectation_matched is not False
                    and "error" not in record.observed
                )
                results[case_id] = {
                    **_stable(record.model_dump(mode="json")), "executionPassed": passed,
                }
                if not passed:
                    failed.add(case_id)
            if not report.passed:
                dialog_errors[scenario.id] = report.error or "DIALOG_EXECUTION_FAILED"
        except Exception as exc:
            case_id = f"{scenario.id}-{scenario.turns[0].turn_id}"
            results[case_id] = {"executionPassed": False, "error": _error_code(exc)}
            dialog_errors[scenario.id] = _error_code(exc)
            failed.add(case_id)

    missing = [case_id for case_id in corpus.case_ids if case_id not in results]
    grounded_ids = {
        case_id for case_id, result in results.items()
        if (result.get("observed", {}).get("grounded") is True or result.get("grounded") is True)
    }
    ungrounded = [case_id for case_id in corpus.eligible_ids if case_id not in grounded_ids]
    failed.update((*missing, *ungrounded))
    report_payload = {
        "schemaVersion": "eval-whole-public-a2.v1", "scope": "PUBLIC_A2_ONLY",
        "backend": "DISPOSABLE_PRODUCTION_SCHEMA_DB_PLAYBACK",
        "qualityEvaluated": False,
        "inventoryManifestHash": corpus.manifest_hash, "datasetFiles": corpus.files,
        "totalCases": len(corpus.case_ids), "generationEligible": len(corpus.eligible_ids),
        "eligibleCaseIds": list(corpus.eligible_ids),
        "groundedEligible": len(set(corpus.eligible_ids) & grounded_ids),
        "assistantTurnsExcluded": corpus.assistant_turns,
        "notRunIds": missing, "ungroundedEligibleIds": ungrounded,
        "dialogErrors": dialog_errors,
        "failedIds": [case_id for case_id in corpus.case_ids if case_id in failed],
        "runtime": runtime_provenance, "results": results, "traces": traces,
        "exitCode": 1 if failed or dialog_errors or not results else 0,
    }
    return {**report_payload, "resultHash": _digest(report_payload)}
