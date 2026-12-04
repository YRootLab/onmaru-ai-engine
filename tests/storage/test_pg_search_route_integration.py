"""Disposable PostgreSQL + pg_search coverage for real retrieval SQL routes.

Set ONMARU_TEST_POSTGRES_DSN only to an isolated database: the shared storage fixture
drops and recreates its ``ai`` schema. Synthetic rows exercise SQL behavior, not search quality.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg.abc import Params

from onmaru_ai.contracts.models import ApprovedQueryPlan, HardFilters
from onmaru_ai.embedding import EmbeddingProfile, EmbeddingService
from onmaru_ai.retrieval.hybrid import HybridRetrievalCoordinator, HybridSearchRequest
from onmaru_ai.retrieval.lexical import (
    LexicalRequest,
    LexicalSearchAdapter,
    PostgresLexicalChunkRepository,
)
from onmaru_ai.retrieval.vector import VectorSearcher, VectorSearchError, VectorSearchFilters
from onmaru_ai.storage.models import Chunk, Document, Embedding, Revision, text_hash
from onmaru_ai.storage.postgres import CorpusSnapshot, PostgresCorpusStore

ROOT = Path(__file__).resolve().parents[2]
PROFILE = EmbeddingProfile(
    profile_id="integration-e5-384",
    model_id="integration-e5",
    model_commit="fixture-v1",
    dimensions=384,
    passage_prefix="passage: ",
    query_prefix="query: ",
)
RUN_ID = "123e4567-e89b-12d3-a456-426614174000"
PLAN_HASH = "sha256:" + "a" * 64


class FixedBackend:
    model_id = PROFILE.model_id
    model_commit = PROFILE.model_commit
    dimensions = PROFILE.dimensions

    def __init__(self, *, output_dimensions: int = 384) -> None:
        self.output_dimensions = output_dimensions

    def encode(self, texts: tuple[str, ...]) -> Sequence[Sequence[float]]:
        return tuple(
            tuple([1.0] + [0.0] * (self.output_dimensions - 1)) for _ in range(len(texts))
        )


@dataclass(frozen=True)
class SearchCase:
    store: PostgresCorpusStore


@pytest.mark.parametrize("fault", [
    "normal", "topic", "missing", "span", "revoke", "version", "authority", "unsupported",
    "topic-missing", "expectation", "excluded", "topic-authority",
    "compare",
    "broad-regions", "result-expectation", "grounding-expectation",
])
def test_validated_dialog_runtime(
    search_case: SearchCase, dsn: str, fault: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from collections.abc import Iterator
    from contextlib import contextmanager
    from dataclasses import replace
    from unittest.mock import Mock

    import httpx
    from onmaru_eval.database import SnapshotGenerationLoader
    from onmaru_eval.llm.recorder import LLMRecorder
    from onmaru_eval.llm.transport import CassetteGeminiTransport
    from onmaru_eval.models import EvaluationCase
    from onmaru_eval.routed_database import RoutedSnapshotGenerationLoader
    from onmaru_eval.runners.e2e import E2ERunner
    from psycopg.rows import dict_row

    from onmaru_ai.corpus.reviewed_facts import (
        ReviewedFactImport,
        validate_and_import_reviewed_facts,
    )
    from onmaru_ai.corpus.revocation import RevocationEvent, RevocationLedger
    from onmaru_ai.generation import GenerationInput
    from onmaru_ai.query.dictionary import CatalogEntry

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Dialog replay must not dispatch HTTP")

    monkeypatch.setattr(httpx.Client, "send", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)
    revision, documents, chunks, embeddings = _bundle()
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as db:
        db.execute((ROOT / "migrations/ai/003_reviewed_facts.sql").read_text())
        for i, (doc, chunk) in enumerate(zip(documents[:2], chunks[:2], strict=True), 1):
            fact = ReviewedFactImport.model_validate({
                "revisionId": revision.revision_id, "factId": f"db-fact-{i}",
                "chunkId": str(chunk.chunk_id), "placeId": doc.source_id,
                "startOffset": chunk.start_offset, "endOffset": chunk.end_offset,
                "factText": chunk.chunk_text, "kind": "FACT", "supportType": "HISTORICAL_FACT",
                "timeScope": "TIMELESS", "relation": None, "reviewStatus": "APPROVED",
                "approvedBy": "public-synthetic-reviewer", "approvedAt": "2026-11-20T00:00:00Z",
            })
            assert validate_and_import_reviewed_facts(db, (fact,), apply=True) == 1
    catalog = tuple(CatalogEntry(
        code=d.source_id, kind="PLACE", display_label=d.title,
        region_code=d.region_code, category_code=d.category_code,
    ) for d in documents) + (
        CatalogEntry(code="KR-11", kind="REGION", display_label="서울"),
        CatalogEntry(code="KR-45", kind="REGION", display_label="전주"),
    )
    root = ROOT / "packages/onmaru-eval/fixtures/offline"
    payload = json.loads((root / "dialog-scenario.json").read_text())
    if fault in {"topic", "topic-missing", "topic-authority"}:
        payload["turns"][0]["query"] = "서울 북촌 한옥마을 추천"
        payload["turns"][1]["query"] = "전주 한옥마을 추천"
    if fault == "unsupported":
        payload["turns"] = [payload["turns"][0], {
            "query": "전주 한옥마을 설명", "stage": "GENERATE",
        }]
    if fault == "authority":
        payload["authorityBounds"]["filters"]["placeIds"] = [documents[0].source_id]
    if fault in {"excluded", "topic-authority"}:
        payload["authorityBounds"]["filters"]["excludedPlaceIds"] = [documents[1].source_id]
    if fault == "expectation":
        payload["turns"][0]["expected"] = {"targets": ["fixture-only-answer"]}
    if fault == "compare":
        payload["authorityBounds"]["filters"]["placeIds"] = [d.source_id for d in documents[:2]]
        payload["turns"][0]["expected"] = {
            "resultPlaceIds": [d.source_id for d in documents[:2]], "grounded": True,
        }
        payload["turns"] = [payload["turns"][0], {
            "query": "첫 번째랑 두 번째 비교", "stage": "PLAN_ONLY",
            "expected": {"operation": "COMPARE"},
        }]
    if fault == "broad-regions":
        payload["authorityBounds"]["filters"]["regionCodes"] = ["KR-11", "KR-45"]
        payload["turns"][1]["query"] = "전주 한옥마을 추천"
    count = 0
    load_turns: list[int] = []
    live = Mock()

    @contextmanager
    def factory() -> Iterator[E2ERunner]:
        nonlocal count
        count += 1
        with search_case.store.snapshot() as snapshot:
            lexical = SnapshotGenerationLoader(snapshot)
            routed = RoutedSnapshotGenerationLoader(snapshot, HybridRetrievalCoordinator(
                lexical_searcher=LexicalSearchAdapter(PostgresLexicalChunkRepository()),
                dense_searcher=_vector_searcher(),
            ))

            def load(case: EvaluationCase, plan: ApprovedQueryPlan) -> GenerationInput:
                load_turns.append(count)
                return (lexical if plan.approved_retrieval_mode == "LEXICAL_ONLY" else routed)(
                    case, plan,
                )

            cassette = root / "dialog-cassette.json"
            if fault in {"missing", "topic-missing"} and count == 2:
                cassette = tmp_path / "missing.json"
            yield E2ERunner(
                catalog=catalog, request_versions=snapshot.versions, generation_input_loader=load,
                transport=CassetteGeminiTransport(LLMRecorder(cassette), live=live),
            )
        if count == 1:
            if fault == "span":
                with psycopg.connect(dsn, autocommit=True) as db:
                    db.execute("UPDATE ai.reviewed_facts SET start_offset=1")
            if fault == "revoke":
                now = datetime.now(UTC)
                RevocationLedger(dsn).apply((RevocationEvent.source_revision(
                    1, "TOUR_API", documents[1].source_id, documents[1].source_revision,
                    "PRIVATE", now,
                ),), heartbeat_sequence=1, heartbeat_at=now)
            if fault == "version":
                next_revision = replace(revision, revision_id="next-dialog-revision")
                assert search_case.store.stage(next_revision, documents, chunks, embeddings)
                search_case.store.activate(
                    next_revision.revision_id, manifest_hash=next_revision.manifest_hash,
                    expected_active=revision.revision_id, expected_revocation_sequence=0,
                )

    from onmaru_eval.cli import main
    from onmaru_eval.dialog_cli import DialogRuntimeHook
    from onmaru_eval.dialog_runtime import DialogReport

    for index, turn in enumerate(payload["turns"], 1):
        turn["turnId"] = str(index)
    if fault in {"normal", "result-expectation", "grounding-expectation"}:
        for turn, doc in zip(payload["turns"][:2], documents[:2], strict=True):
            turn["expected"] = {"resultPlaceIds": [doc.source_id], "grounded": True}
    source = tmp_path / "public-cases.json"
    source.write_text(json.dumps({
        "schemaVersion": "eval-public-dialog.v1", "publicFixture": True, "cases": [payload],
    }, ensure_ascii=False))
    output = tmp_path / "db-cli-report.json"
    status = main(["dialog", "--scenario", str(source), "--output", str(output)],
                  dialog_hook=DialogRuntimeHook(factory, catalog))
    body = json.loads(output.read_text())
    if fault in {"result-expectation", "grounding-expectation"}:
        # Re-run actual SQL/evidence/generation with poisoned judge inputs only.
        assert status == 0
        baseline = body["cases"][0]
        if fault == "result-expectation":
            payload["turns"][0]["expected"]["resultPlaceIds"] = ["wrong-generated-place"]
        else:
            payload["turns"][0]["expected"]["grounded"] = False
        source.write_text(json.dumps({
            "schemaVersion": "eval-public-dialog.v1", "publicFixture": True, "cases": [payload],
        }, ensure_ascii=False))
        status = main(["dialog", "--scenario", str(source), "--output", str(output)],
                      dialog_hook=DialogRuntimeHook(factory, catalog))
        body = json.loads(output.read_text())
        failed = body["cases"][0]
        assert failed["error"] == "EXPECTATION_MISMATCH"
        assert failed["context"] == baseline["context"]
        assert failed["grounded_generation_turns"] == 2
        assert load_turns == [1, 2, 4, 5]
        assert failed["turns"][0]["expectation_matched"] is False
        for before, after in zip(baseline["turns"], failed["turns"], strict=True):
            assert before["observed"] == after["observed"]
            assert before["context_after"] == after["context_after"]
    assert body["backend"] == "PYTHON_HARNESS"
    data = body["cases"][0]
    report = DialogReport.model_validate({key: data[key] for key in (
        "passed", "turns", "context", "error",
    )})
    assert status == report.exit_code
    succeeds = fault in {"normal", "topic", "compare", "broad-regions"}
    assert report.passed == succeeds, report.model_dump()
    assert not report.turns[0].context_before.last_results
    assert report.turns[0].context_after.last_results[0].place_id == documents[0].source_id
    if fault in {"normal", "topic"}:
        assert report.generation_turns == report.grounded_generation_turns == 2
        assert report.plan_only_turns == 1
        assert report.context.last_results[0].place_id == documents[1].source_id
        targets = report.turns[2].observed["questionFrame"]["targetPlaceIds"]
        assert targets == [documents[1].source_id]
    if fault == "normal":
        excluded = report.turns[1].observed["proposedFilters"]["excludedPlaceIds"]
        assert documents[0].source_id in excluded
    if fault == "topic":
        assert report.turns[1].observed["contextReset"] == "TOPIC_SHIFT"
        assert not report.turns[1].context_before.last_results
        assert report.context.shown_place_ids == (documents[1].source_id,)
    if fault in {"version", "revoke"}:
        assert report.error == "CONTEXT_VERSION_CHANGED"
        assert not report.context.last_results and report.grounded_generation_turns == 1
        from onmaru_ai.query.interpretation import InterpretationError
        from onmaru_ai.query.references import ReferenceResolver
        with pytest.raises(InterpretationError):
            ReferenceResolver(catalog=catalog).resolve("첫 번째 곳 설명", report.context)
    if fault == "unsupported":
        assert report.turns[-1].observed["generationError"] == "UNSUPPORTED_OPERATION"
        unsupported_targets = report.turns[-1].observed["questionFrame"]["targetPlaceIds"]
        assert unsupported_targets == [documents[1].source_id]
        assert load_turns == [1]
    if fault in {"topic-missing", "topic-authority"}:
        assert report.turns[1].observed["contextReset"] == "TOPIC_SHIFT"
        assert not report.context.last_results and not report.context.shown_place_ids
    if fault == "expectation":
        assert report.error == "EXPECTATION_MISMATCH"
        assert report.grounded_generation_turns == 2 and report.plan_only_turns == 1
        assert report.context.last_results[0].place_id == documents[1].source_id
    if fault in {"missing", "span", "authority", "unsupported", "excluded"}:
        assert report.context.last_results[0].place_id == documents[0].source_id
    if fault in {"excluded", "topic-authority"}:
        exclusions = report.turns[1].observed["proposedFilters"]["excludedPlaceIds"]
        assert documents[1].source_id in exclusions
    if fault == "compare":
        ids = [p.place_id for p in report.turns[0].context_after.last_results]
        assert len(ids) == 2
        assert report.turns[1].observed["questionFrame"]["targetPlaceIds"] == ids
        assert report.generation_turns == report.grounded_generation_turns == 1
        assert report.plan_only_turns == 1
    if fault == "broad-regions":
        assert "where" not in report.turns[0].context_after.need_state
        assert report.context.last_results[0].place_id == documents[1].source_id
    assert report.exit_code == (0 if succeeds else 1)
    live.generate.assert_not_called()


@pytest.mark.parametrize("mode,query", [
    ("DENSE_ONLY", "한적한 장소 추천"), ("HYBRID", "북촌 한옥마을 전통 문화"),
])
@pytest.mark.parametrize("fault", [
    "none", "missing", "version", "empty", "excluded", "revoked-place", "revoked-source",
    "profile", "dimensions", "normalization", "span", "run", "plan", "versions",
    "source", "place", "stage", "index",
])
def test_routed_snapshot_to_generation(
    search_case: SearchCase, dsn: str, mode: str, query: str, fault: str,
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import Mock

    from onmaru_eval.llm.recorder import LLMRecorder
    from onmaru_eval.llm.transport import CassetteGeminiTransport
    from onmaru_eval.models import CaseExpected, EvaluationCase
    from onmaru_eval.routed_database import RoutedSnapshotGenerationLoader
    from onmaru_eval.runners.e2e import E2ERunner
    from psycopg.rows import dict_row

    from onmaru_ai.contracts.models import CandidateSet
    from onmaru_ai.corpus.reviewed_facts import (
        ReviewedFactImport,
        validate_and_import_reviewed_facts,
    )
    from onmaru_ai.corpus.revocation import RevocationEvent, RevocationLedger
    from onmaru_ai.generation import GenerationInput

    revision, documents, chunks, _ = _bundle()
    doc, chunk = documents[0], chunks[0]
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as db:
        db.execute((ROOT / "migrations/ai/003_reviewed_facts.sql").read_text())
        fact = ReviewedFactImport.model_validate({
            "revisionId": revision.revision_id, "factId": "db-fact-1",
            "chunkId": str(chunk.chunk_id), "placeId": doc.source_id,
            "startOffset": chunk.start_offset, "endOffset": chunk.end_offset,
            "factText": chunk.chunk_text, "kind": "FACT", "supportType": "HISTORICAL_FACT",
            "timeScope": "TIMELESS", "relation": None, "reviewStatus": "APPROVED",
            "approvedBy": "public-synthetic-reviewer", "approvedAt": "2026-11-20T00:00:00Z",
        })
        assert validate_and_import_reviewed_facts(db, (fact,), apply=True) == 1
        if fault == "span":
            db.execute("UPDATE ai.reviewed_facts SET start_offset=1")
        if fault == "index":
            db.execute("DROP INDEX ai.chunks_search_bm25_idx")
    if fault.startswith("revoked-"):
        now = datetime.now(UTC)
        event = (
            RevocationEvent.place(1, doc.place_id, "PRIVATE", now)
            if fault == "revoked-place" else
            RevocationEvent.source_revision(
                1, "TOUR_API", doc.source_id, doc.source_revision, "PRIVATE", now,
            )
        )
        RevocationLedger(dsn).apply((event,), heartbeat_sequence=1, heartbeat_at=now)
    filters = {"placeIds": [doc.source_id]}
    if fault == "empty":
        filters = {"placeIds": ["absent-public-place"]}
    if fault == "excluded":
        filters = {"excludedPlaceIds": [doc.source_id], "placeIds": [doc.source_id]}
    case = EvaluationCase(
        id=f"db-{mode}", query=query, expected=CaseExpected(),
        authorityBounds={"filters": {
            "filterHash": "sha256:" + "a" * 64, "publicOnly": True,
            "regionCodes": None, "categoryCodes": None, "pinnedPlaceIds": [],
            "excludedPlaceIds": [], **filters,
        }},
    )
    backend = FixedBackend(output_dimensions=3 if fault == "dimensions" else 384)
    if fault == "normalization":
        monkeypatch.setattr(backend, "encode", lambda texts: tuple([0.0] * 384 for _ in texts))
    dense = VectorSearcher(EmbeddingService(backend, profile=PROFILE))
    router = HybridRetrievalCoordinator(
        lexical_searcher=LexicalSearchAdapter(PostgresLexicalChunkRepository()),
        dense_searcher=dense,
    )
    execute = router.execute
    statuses: list[str] = []

    def observe(request: HybridSearchRequest, snapshot: CorpusSnapshot) -> CandidateSet:
        assert request.plan.approved_route == mode
        assert request.plan.approved_retrieval_mode == mode
        assert request.allow_relaxation is False
        result = execute(request, snapshot)
        statuses.append(result.retrieval_status)
        if fault == "run":
            return result.model_copy(update={"run_id": "123e4567-e89b-12d3-a456-426614174000"})
        if fault == "plan":
            return result.model_copy(update={"plan_hash": "sha256:" + "b" * 64})
        if fault == "versions":
            return result.model_copy(update={"versions": result.versions.model_copy(
                update={"corpus_revision": "wrong"},
            )})
        if fault == "stage":
            return result.model_copy(update={"stage": "LEXICAL"})
        if fault in {"source", "place"}:
            changed = result.candidates[0].model_copy(update={
                "source_id" if fault == "source" else "place_id": "outside-approved",
            })
            return result.model_copy(update={"candidates": (changed,)})
        return result

    monkeypatch.setattr(router, "execute", observe)
    live = Mock()
    cassette = ROOT / "packages/onmaru-eval/fixtures/offline/routed-database-cassette.json"
    if fault == "missing":
        cassette = tmp_path / "absent.json"
    with search_case.store.snapshot() as snapshot:
        if fault == "profile":
            from dataclasses import replace
            snapshot = replace(snapshot, embedding_profile_id="wrong-profile")
        loader = RoutedSnapshotGenerationLoader(snapshot, router)

        def load(case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
            data = loader(case, approved)
            assert data.approved_plan == approved
            assert data.verified_facts[0].text == chunk.chunk_text
            return data

        versions = snapshot.versions
        if fault == "version":
            versions = versions.model_copy(update={"corpus_revision": "wrong"})
        runner = E2ERunner(
            generation_input_loader=load, request_versions=versions,
            transport=CassetteGeminiTransport(LLMRecorder(cassette), live=live),
        )
        result = runner.run_case(case)
        succeeds = fault == "none" or (fault == "index" and mode == "DENSE_ONLY")
        assert result.passed == succeeds, result.model_dump()
        if succeeds:
            assert statuses == ["COMPLETE"]
            assert runner.run_case(case).observed["proposal"] == result.observed["proposal"]
        if fault in {"profile", "dimensions", "normalization"}:
            assert statuses == ["FAILED" if mode == "DENSE_ONLY" else "DEGRADED"]
        if fault == "index" and mode == "HYBRID":
            assert statuses == ["DEGRADED"]
        if fault in {"empty", "revoked-place", "revoked-source"}:
            assert statuses == ["NO_EVIDENCE"]
        live.generate.assert_not_called()


@pytest.mark.parametrize("fault", [
    "none", "missing-cassette", "allowlist", "excluded", "version", "span",
    "source-revision", "snapshot-changed", "input", "approval", "evidence",
    "revoked-place", "revoked-source",
])
def test_snapshot_search_to_actual_e2e_generation(
    search_case: SearchCase, dsn: str, fault: str, tmp_path: Path,
) -> None:
    from dataclasses import replace
    from unittest.mock import Mock

    from onmaru_eval.database import SnapshotGenerationLoader
    from onmaru_eval.llm.recorder import LLMRecorder
    from onmaru_eval.llm.transport import CassetteGeminiTransport
    from onmaru_eval.models import CaseExpected, EvaluationCase
    from onmaru_eval.runners.e2e import E2ERunner
    from psycopg.rows import dict_row

    from onmaru_ai.corpus.reviewed_facts import (
        ReviewedFactImport,
        validate_and_import_reviewed_facts,
    )
    from onmaru_ai.corpus.revocation import RevocationEvent, RevocationLedger
    from onmaru_ai.generation import GenerationInput
    from onmaru_ai.query.dictionary import CatalogEntry

    revision, documents, chunks, _ = _bundle()
    document, chunk = documents[0], chunks[0]
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as db:
        db.execute((ROOT / "migrations/ai/003_reviewed_facts.sql").read_text())
        fact = ReviewedFactImport.model_validate({
            "revisionId": revision.revision_id, "factId": "db-fact-1",
            "chunkId": str(chunk.chunk_id), "placeId": document.source_id,
            "startOffset": chunk.start_offset, "endOffset": chunk.end_offset,
            "factText": chunk.chunk_text, "kind": "FACT", "supportType": "HISTORICAL_FACT",
            "timeScope": "TIMELESS", "relation": None, "reviewStatus": "APPROVED",
            "approvedBy": "public-synthetic-reviewer", "approvedAt": "2026-11-20T00:00:00Z",
        })
        assert validate_and_import_reviewed_facts(db, (fact,), apply=True) == 1
        if fault == "span":
            db.execute("UPDATE ai.reviewed_facts SET start_offset=1")
        if fault == "source-revision":
            db.execute("UPDATE ai.documents SET source_revision='changed'")
    if fault in {"revoked-place", "revoked-source"}:
        now = datetime.now(UTC)
        event = (
            RevocationEvent.place(1, document.place_id, "PRIVATE", now)
            if fault == "revoked-place" else
            RevocationEvent.source_revision(
                1, "TOUR_API", document.source_id, document.source_revision, "PRIVATE", now,
            )
        )
        RevocationLedger(dsn).apply((event,), heartbeat_sequence=1, heartbeat_at=now)
    catalog = (CatalogEntry(
        code=document.source_id, kind="PLACE", display_label=document.title,
    ),)
    case = EvaluationCase(id="db-bukchon", query="북촌 한옥마을 추천", expected=CaseExpected())
    if fault == "allowlist":
        case = case.model_copy(update={"authority_bounds": {"filters": _filters(
            placeIds=("p-tourapi-jeonju",),
        ).model_dump(by_alias=True)}})
    if fault == "excluded":
        case = case.model_copy(update={"context": {"excludedPlaceIds": [document.source_id]}})
    cassette = ROOT / "packages/onmaru-eval/fixtures/offline/database-cassette.json"
    if fault == "missing-cassette":
        cassette = tmp_path / "absent.json"
    live = Mock()
    with search_case.store.snapshot() as snapshot:
        loader = SnapshotGenerationLoader(snapshot)
        approvals: list[ApprovedQueryPlan] = []

        def load(case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
            approvals.append(approved)
            if fault == "snapshot-changed":
                next_revision = replace(revision, revision_id="next-db-revision")
                assert search_case.store.stage(next_revision, documents, chunks, _bundle()[3])
                search_case.store.activate(
                    next_revision.revision_id, manifest_hash=next_revision.manifest_hash,
                    expected_active=revision.revision_id, expected_revocation_sequence=0,
                )
                with search_case.store.snapshot() as changed:
                    return SnapshotGenerationLoader(changed)(case, approved)
            data = loader(case, approved)
            assert data.approved_plan == approved
            if fault == "input":
                return data.model_copy(update={"operation": "COMPARE"})
            if fault == "approval":
                changed_plan = approved.model_copy(update={"semantic_query": "changed"})
                return data.model_copy(update={"approved_plan": changed_plan})
            if fault == "evidence":
                changed_evidence = data.evidence_set.evidence[0].model_copy(
                    update={"start_offset": 1},
                )
                return data.model_copy(update={"evidence_set": data.evidence_set.model_copy(
                    update={"evidence": (changed_evidence,)},
                )})
            if fault == "none":
                assert data.documents[0].source_revision == document.source_revision
                assert text_hash(data.documents[0].text) == document.content_hash
                assert data.verified_facts[0].text == chunk.chunk_text
            return data

        versions = snapshot.versions
        if fault == "version":
            versions = versions.model_copy(update={"corpus_revision": "wrong-revision"})
        runner = E2ERunner(
            catalog=catalog, request_versions=versions, generation_input_loader=load,
            transport=CassetteGeminiTransport(LLMRecorder(cassette), live=live),
        )
        result = runner.run_case(case)
        if fault in {"allowlist", "excluded"}:
            # The actual planner refuses the out-of-bounds named place before DB access.
            assert not approvals
            assert result.observed["route"] == "CLARIFY_OR_SCOPE"
        else:
            assert approvals, result.model_dump()
        assert result.passed == (fault == "none"), result.model_dump()
        if fault == "none":
            from onmaru_ai.contracts.models import ConversationContext, LastResultPlace
            observed_ids = tuple(
                place["placeId"] for place in result.observed["proposal"]["places"]
            )
            context = ConversationContext(
                last_results=tuple(LastResultPlace(place_id=place) for place in observed_ids),
                shown_place_ids=observed_ids,
            )
            again = runner.run_turn(case, conversation_context=context)
            # The contextual plan includes CONTINUE, so its approval/artifact hash differs.
            first_proposal = dict(result.observed["proposal"])
            contextual_proposal = dict(again.observed["proposal"])
            assert first_proposal.pop("planHash") != contextual_proposal.pop("planHash")
            assert first_proposal == contextual_proposal
            assert result.observed["grounded"] is True
            next_plan = runner.observe_plan(EvaluationCase(
                id="observed-reference", query="첫 번째 곳 설명", expected=CaseExpected(),
            ), conversation_context=context)
            assert next_plan.plan.question_frame.target_place_ids == observed_ids[:1]
            assert next_plan.plan.question_frame.operation == "EXPLAIN"
            assert next_plan.stage == "PLAN_ONLY" and not next_plan.grounded
        live.generate.assert_not_called()


def _bundle() -> tuple[
    Revision, tuple[Document, ...], tuple[Chunk, ...], tuple[Embedding, ...]
]:
    now = datetime(2026, 11, 20, tzinfo=UTC)
    specs = (
        (
            "p-tourapi-bukchon",
            "북촌 한옥마을",
            "KR-11",
            "HANOK",
            "북촌 한옥마을은 서울 도심의 한옥과 전통 주거 문화를 볼 수 있습니다.",
            1,
        ),
        (
            "p-tourapi-jeonju",
            "전주 한옥마을",
            "KR-45",
            "HANOK",
            "전주 한옥마을에서 전통 한옥과 문화를 즐길 수 있습니다.",
            2,
        ),
        (
            "p-tourapi-museum",
            "국립현대미술관 서울관",
            "KR-11",
            "CULTURE_ART",
            "서울관은 현대 미술 전시를 관람하는 미술관입니다.",
            3,
        ),
    )
    documents: list[Document] = []
    chunks: list[Chunk] = []
    embeddings: list[Embedding] = []
    for source_id, title, region, category, body, number in specs:
        document_id = UUID(f"00000000-0000-0000-0000-{number:012d}")
        place_id = UUID(f"10000000-0000-0000-0000-{number:012d}")
        chunk_id = UUID(f"20000000-0000-0000-0000-{number:012d}")
        documents.append(
            Document(
                document_id=document_id,
                place_id=place_id,
                source_type="TOUR_API",
                source_id=source_id,
                source_revision="fixture-r1",
                title=title,
                published_at=now,
                collected_at=now,
                license_code="KOGL-1",
                region_code=region,
                category_code=category,
                normalized_text=body,
                content_hash=text_hash(body),
            )
        )
        chunks.append(
            Chunk(
                chunk_id=chunk_id,
                document_id=document_id,
                ordinal=0,
                start_offset=0,
                end_offset=len(body),
                chunk_text=body,
                content_hash=text_hash(body),
                search_text=f"{title} {body}",
            )
        )
        vector = tuple(1.0 if position == number - 1 else 0.0 for position in range(384))
        embeddings.append(Embedding(chunk_id, PROFILE.profile_id, vector))
    document_tuple = tuple(documents)
    revision = Revision(
        revision_id="pg-search-route-integration",
        source_revision="catalog-fixture-r1",
        embedding_profile_id=PROFILE.profile_id,
        chunker_version="integration-v1",
        dictionary_version="questions-1",
        config_hash=text_hash("pg-search-route-integration"),
        document_hashes=tuple(
            sorted(((item.document_id, item.digest()) for item in document_tuple), key=str)
        ),
        chunk_count=len(chunks),
        embedding_count=len(embeddings),
    )
    return revision, document_tuple, tuple(chunks), tuple(embeddings)


def test_entire_public_a2_reports_missing_generation_without_shrinking_denominator(
    search_case: SearchCase, db: psycopg.Connection[tuple[object, ...]],
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from collections.abc import Iterator
    from contextlib import contextmanager

    import httpx
    from onmaru_eval.cli import main
    from onmaru_eval.corpus_runtime import SnapshotCorpusRuntime, run_public_a2
    from onmaru_eval.whole_corpus import load_public_a2

    from onmaru_ai.query.dictionary import CatalogEntry

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Whole public corpus replay must not dispatch HTTP")

    monkeypatch.setattr(httpx.Client, "send", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)
    db.execute((ROOT / "migrations/ai/003_reviewed_facts.sql").read_text())
    _, documents, _, _ = _bundle()
    catalog = tuple(CatalogEntry(
        code=d.source_id, kind="PLACE", display_label=d.title,
        region_code=d.region_code, category_code=d.category_code,
    ) for d in documents)
    corpus = load_public_a2(ROOT / "evals/datasets")

    @contextmanager
    def factory() -> Iterator[SnapshotCorpusRuntime]:
        with search_case.store.snapshot() as snapshot:
            yield SnapshotCorpusRuntime(
                snapshot, catalog=catalog,
                coordinator=HybridRetrievalCoordinator(
                    lexical_searcher=LexicalSearchAdapter(PostgresLexicalChunkRepository()),
                    dense_searcher=_vector_searcher(),
                ),
                cassette=ROOT / "packages/onmaru-eval/fixtures/offline/database-cassette.json",
            )

    output = tmp_path / "whole-public-a2.json"
    assert main([
        "corpus", "--datasets", str(ROOT / "evals/datasets"), "--output", str(output),
    ], corpus_factory=factory) == 1
    first = json.loads(output.read_text())
    second = run_public_a2(corpus, factory)
    assert first == second  # Reports retain all observations except nondeterministic latency.
    assert first["exitCode"] == 1
    assert first["totalCases"] == 200
    assert first["generationEligible"] == 146
    assert first["groundedEligible"] == 0
    assert first["assistantTurnsExcluded"] == 20
    assert set(first["results"]) | set(first["notRunIds"]) == set(corpus.case_ids)
    assert not (set(first["results"]) & set(first["notRunIds"]))
    assert len(first["results"]) >= 190  # 180 singles and first user turn in every scenario.
    assert first["notRunIds"]  # Dependent turns after failure stay explicitly unexecuted.
    assert first["traces"]  # Actual approved DB retrieval, not a catalog-scoring substitute.
    assert any(trace["retrievalAttempted"] for trace in first["traces"])
    assert all(trace["retrievalAttempted"] == (trace["route"] in {
        "LEXICAL_ONLY", "DENSE_ONLY", "HYBRID",
    }) for trace in first["traces"])
    assert first["runtime"]["documentCount"] == 3
    assert first["runtime"]["manifestHash"] == _bundle()[0].manifest_hash
    assert first["runtime"]["versions"]["corpusRevision"] == "pg-search-route-integration"
    assert len(first["runtime"]["cassetteHash"]) == 71


@pytest.mark.parametrize("fault", [
    "none", "missing-recording", "source", "cassette-change", "unsupported-operation",
])
def test_corpus_snapshot_runtime_generates_and_fails_closed(
    search_case: SearchCase, db: psycopg.Connection[tuple[object, ...]], dsn: str,
    fault: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from collections.abc import Iterator
    from contextlib import contextmanager

    import httpx
    from onmaru_eval.corpus_runtime import SnapshotCorpusRuntime, run_public_a2
    from onmaru_eval.models import CaseExpected, EvaluationCase
    from onmaru_eval.whole_corpus import load_public_a2
    from psycopg.rows import dict_row

    from onmaru_ai.corpus.reviewed_facts import (
        ReviewedFactImport,
        validate_and_import_reviewed_facts,
    )
    from onmaru_ai.query.dictionary import CatalogEntry

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Snapshot corpus replay must never dispatch HTTP")

    monkeypatch.setattr(httpx.Client, "send", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)
    db.execute((ROOT / "migrations/ai/003_reviewed_facts.sql").read_text())
    revision, documents, chunks, _ = _bundle()
    document, chunk = documents[0], chunks[0]
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as connection:
        fact = ReviewedFactImport.model_validate({
            "revisionId": revision.revision_id, "factId": "db-fact-1",
            "chunkId": str(chunk.chunk_id), "placeId": document.source_id,
            "startOffset": chunk.start_offset, "endOffset": chunk.end_offset,
            "factText": chunk.chunk_text, "kind": "FACT", "supportType": "HISTORICAL_FACT",
            "timeScope": "TIMELESS", "relation": None, "reviewStatus": "APPROVED",
            "approvedBy": "public-synthetic-reviewer", "approvedAt": "2026-11-20T00:00:00Z",
        })
        assert validate_and_import_reviewed_facts(connection, (fact,), apply=True) == 1
        if fault == "source":
            connection.execute("UPDATE ai.documents SET normalized_text='changed'")
    catalog = (CatalogEntry(
        code=document.source_id, kind="PLACE", display_label=document.title,
    ),)
    cassette = tmp_path / "cassette.json"
    original = ROOT / "packages/onmaru-eval/fixtures/offline/database-cassette.json"
    cassette.write_bytes(b'{"recordings": {}}' if fault == "missing-recording"
                         else original.read_bytes())
    count = 0

    @contextmanager
    def factory() -> Iterator[SnapshotCorpusRuntime]:
        nonlocal count
        count += 1
        if fault == "cassette-change" and count == 2:
            cassette.write_bytes(cassette.read_bytes() + b"\n")
        with search_case.store.snapshot() as snapshot:
            yield SnapshotCorpusRuntime(
                snapshot, catalog=catalog,
                coordinator=HybridRetrievalCoordinator(
                    lexical_searcher=LexicalSearchAdapter(PostgresLexicalChunkRepository()),
                    dense_searcher=_vector_searcher(),
                ), cassette=cassette,
            )

    if fault == "cassette-change":
        report = run_public_a2(load_public_a2(ROOT / "evals/datasets"), factory)
        assert report["exitCode"] == 1
        assert report["results"]["journey-gold-002"]["error"] == "CORPUS_RUNTIME_PROVENANCE_CHANGED"
        return
    if fault == "source":
        with pytest.raises(ValueError, match="corrupt snapshot source bytes"), factory():
            pass
        return
    with factory() as runtime:
        case = EvaluationCase(
            id="db-bukchon", expected=CaseExpected(),
            query=("북촌 한옥마을 설명" if fault == "unsupported-operation"
                   else "북촌 한옥마을 추천"),
        )
        result = runtime.runner.run_case(case, recommendation_only=True)
        assert result.passed == (fault == "none"), result.model_dump()
        assert result.observed["grounded"] == (fault == "none")
        if fault == "unsupported-operation":
            assert result.observed["generationError"] == "UNSUPPORTED_OPERATION"
            assert runtime.traces == []
            return
        assert runtime.traces[0]["generationInputBuilt"] is True
        assert runtime.traces[0]["retrievalAttempted"] is True
        assert runtime.traces[0]["evidenceIds"]
        assert runtime.provenance["reviewedFactsCount"] == 1
        assert runtime.provenance["sourceHashes"][0]["source_id"] == "p-tourapi-bukchon"
        assert runtime.provenance["sourceHashes"][0]["content_hash"] == document.content_hash
        assert len(runtime.traces[0]["inputHash"]) == 71


@pytest.fixture
def search_case(
    db: psycopg.Connection[tuple[object, ...]], dsn: str
) -> SearchCase:
    extension = db.execute(
        "SELECT extversion FROM pg_extension WHERE extname='pg_search'"
    ).fetchone()
    if extension is None or extension[0] != "0.27.0":
        if os.environ.get("ONMARU_REQUIRE_PG_SEARCH") == "1":
            pytest.fail("Required integration lane must provide pg_search 0.27.0")
        pytest.skip("requires the PostgreSQL 17 + pgvector + pg_search 0.27.0 image")
    migration = ROOT / "migrations" / "ai" / "004_pg_search_bm25.sql"
    db.execute(migration.read_text(encoding="utf-8"))
    store = PostgresCorpusStore(dsn)
    revision, documents, chunks, embeddings = _bundle()
    assert store.stage(revision, documents, chunks, embeddings)
    store.activate(
        revision.revision_id,
        manifest_hash=revision.manifest_hash,
        expected_active=None,
        expected_revocation_sequence=0,
    )
    return SearchCase(store)


def _filters(**changes: object) -> HardFilters:
    values: dict[str, object] = {
        "filterHash": "sha256:" + "b" * 64,
        "publicOnly": True,
        "placeIds": None,
        "regionCodes": None,
        "categoryCodes": ("HANOK",),
        "pinnedPlaceIds": (),
        "excludedPlaceIds": (),
    }
    values.update(changes)
    return HardFilters.model_validate(values)


def _lexical_request(snapshot: CorpusSnapshot, **filter_changes: object) -> LexicalRequest:
    return LexicalRequest.model_validate(
        {
            "runId": RUN_ID,
            "planHash": PLAN_HASH,
            "versions": snapshot.versions,
            "query": "북촌 한옥마을",
            "filters": _filters(**filter_changes),
            "indexVersion": "ko-bm25-v1",
        }
    )


def _approved_plan(snapshot: CorpusSnapshot, mode: str) -> ApprovedQueryPlan:
    fixture = ROOT / "tests" / "contracts" / "fixtures" / "accepted-approved-hybrid.json"
    payload = json.loads(fixture.read_text(encoding="utf-8"))["payload"]
    plan = ApprovedQueryPlan.model_validate(payload)
    filters = _filters()
    return plan.model_copy(
        update={
            "approved_retrieval_mode": mode,
            "approved_filters": filters,
            "semantic_query": "북촌 한옥마을",
            "versions": snapshot.versions,
        }
    )


def _vector_searcher(*, output_dimensions: int = 384) -> VectorSearcher:
    service = EmbeddingService(FixedBackend(output_dimensions=output_dimensions), profile=PROFILE)
    return VectorSearcher(service)


@pytest.mark.parametrize(("selector_path", "optional_error"), [
    ("ranked", None), ("places", None),
    ("ranked", "chunks"), ("places", "chunks"), ("ranked", "reviewed"),
])
def test_tier_b_schema_and_optional_failure_recovery(
    search_case: SearchCase, dsn: str, monkeypatch: pytest.MonkeyPatch,
    selector_path: str, optional_error: str | None,
) -> None:
    """Public IDs live on documents; a failed optional span must preserve the snapshot."""
    from onmaru_ai.contracts.models import CandidateSet
    from onmaru_ai.retrieval.evidence import EvidenceSelector

    _, documents, chunks, _ = _bundle()
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute((ROOT / "migrations/ai/003_reviewed_facts.sql").read_text())
        doc, chunk = documents[1], chunks[1]
        db.execute(
            """INSERT INTO ai.reviewed_facts
               (revision_id, fact_id, chunk_id, place_id, start_offset, end_offset,
                fact_text, kind, support_type, time_scope, review_status, approved_by, approved_at)
               VALUES (%s, 'required-fact', %s, %s, 0, %s, %s, 'FACT', 'HISTORICAL_FACT',
                       'TIMELESS', 'APPROVED', 'synthetic-reviewer', now())""",
            ("pg-search-route-integration", chunk.chunk_id, doc.source_id,
             chunk.end_offset, chunk.chunk_text),
        )

    original_execute = psycopg.Connection.execute
    injected = False

    def execute_with_optional_failure(
        self: psycopg.Connection[Any], query: Any, params: Params | None = None,
        **kwargs: Any,
    ) -> psycopg.Cursor[Any]:
        nonlocal injected
        target = "FROM ai.reviewed_facts f" if optional_error == "reviewed" else "FROM ai.chunks c"
        if optional_error and not injected and target in str(query):
            injected = True
            # A real server-side error, so catching it alone leaves PostgreSQL INERROR.
            return original_execute(self, "SELECT 1 / 0")
        return original_execute(self, query, params, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "execute", execute_with_optional_failure)
    selector = EvidenceSelector()
    with search_case.store.snapshot() as snapshot:
        plan = _approved_plan(snapshot, "HYBRID").model_copy(
            update={"approved_route": "SQL_PLUS_RETRIEVAL"}
        )
        first_doc, first_chunk = documents[0], chunks[0]
        if selector_path == "ranked":
            candidates = CandidateSet.model_validate({
                "schemaVersion": "ai-candidate-set.v1", "runId": str(plan.run_id),
                "planHash": plan.approved_plan_hash, "versions": snapshot.versions,
                "stage": "RERANK", "retrievalStatus": "COMPLETE", "latencyMs": 0,
                "candidates": [],
            })
            evidence = selector.select_evidence(candidates, [{
                "place_id": first_doc.source_id, "chunk_id": str(first_chunk.chunk_id),
                "source_id": first_doc.source_id, "source_revision": first_doc.source_revision,
                "corpus_place_uuid": str(first_doc.place_id),
            }], snapshot=snapshot)
        else:
            evidence = selector.select_for_places(plan, [first_doc.source_id], snapshot=snapshot)

        if optional_error == "reviewed":
            assert not evidence.evidence  # Existing skip-on-review-lookup-failure behavior.
        else:
            assert len(evidence.evidence) == 1
            item = evidence.evidence[0]
            assert item.place_id == "p-tourapi-bukchon"
            assert item.tier == ("A" if optional_error else "B")
        if optional_error is None:
            assert item.chunk_id == "20000000-0000-0000-0000-000000000001"
            assert (item.start_offset, item.end_offset) == (0, len(first_doc.normalized_text))
            assert item.source_revision == "fixture-r1"

        # This required reviewed-fact query must still succeed in the same read-only snapshot.
        required = selector.select_for_places(plan, ["p-tourapi-jeonju"], snapshot=snapshot)
        assert [(ev.place_id, ev.tier) for ev in required.evidence] == [
            ("p-tourapi-jeonju", "C")
        ]
        assert snapshot.connection.execute("SHOW transaction_isolation").fetchone() == {
            "transaction_isolation": "repeatable read"
        }
        assert snapshot.connection.execute("SHOW transaction_read_only").fetchone() == {
            "transaction_read_only": "on"
        }
    assert injected == (optional_error is not None)


def test_pg_search_lexical_korean_filters_and_topk_order(search_case: SearchCase) -> None:
    with search_case.store.snapshot() as snapshot:
        candidates = LexicalSearchAdapter(PostgresLexicalChunkRepository()).search(
            _lexical_request(snapshot), snapshot
        )
    assert candidates.candidates
    assert all(item.source_id != "p-tourapi-museum" for item in candidates.candidates)
    scores = [item.score for item in candidates.candidates]
    assert scores == sorted(scores, reverse=True)
    assert len(candidates.candidates) <= 20


def test_lexical_allowlist_and_exclusion_are_applied_in_database(search_case: SearchCase) -> None:
    adapter = LexicalSearchAdapter(PostgresLexicalChunkRepository())
    with search_case.store.snapshot() as snapshot:
        allowed = adapter.search(
            _lexical_request(snapshot, placeIds=("p-tourapi-bukchon",)), snapshot,
        )
        assert {c.place_id for c in allowed.candidates} == {"p-tourapi-bukchon"}
        excluded = adapter.search(_lexical_request(
            snapshot, excludedPlaceIds=("p-tourapi-bukchon",)), snapshot)
        assert all(c.place_id != "p-tourapi-bukchon" for c in excluded.candidates)


@pytest.mark.parametrize("field,value", [
    ("corpus_revision", "other-revision"), ("config_hash", "sha256:" + "c" * 64),
    ("question_dictionary_version", "other-dictionary"), ("source_revocation_sequence", 9),
])
def test_lexical_version_mismatch_is_not_searched(
    search_case: SearchCase, field: str, value: object,
) -> None:
    from onmaru_ai.retrieval.lexical import LexicalIndexError

    with search_case.store.snapshot() as snapshot:
        request = _lexical_request(snapshot)
        request = request.model_copy(update={
            "versions": request.versions.model_copy(update={field: value}),
        })
        with pytest.raises(LexicalIndexError):
            LexicalSearchAdapter(PostgresLexicalChunkRepository()).search(request, snapshot)


@pytest.mark.parametrize("fault", ["stale", "sequence", "inactive", "missing-index"])
def test_snapshot_and_index_fail_closed(
    search_case: SearchCase, db: psycopg.Connection[tuple[object, ...]], fault: str,
) -> None:
    from onmaru_ai.retrieval.lexical import LexicalIndexError
    from onmaru_ai.storage.postgres import CorpusStorageError

    if fault == "stale":
        db.execute("UPDATE ai.revocation_state SET heartbeat_at='2000-01-01T00:00:00Z'")
    elif fault == "sequence":
        db.execute("UPDATE ai.revocation_state SET sequence=1")
    elif fault == "inactive":
        db.execute("UPDATE ai.corpus_revisions SET state='RETIRED'")
    else:
        db.execute("DROP INDEX ai.chunks_search_bm25_idx")
    with (
        pytest.raises((CorpusStorageError, LexicalIndexError)),
        search_case.store.snapshot() as snapshot,
    ):
        LexicalSearchAdapter(PostgresLexicalChunkRepository()).search(
            _lexical_request(snapshot), snapshot,
        )


def test_nonpublic_documents_cannot_enter_snapshot(
    search_case: SearchCase, db: psycopg.Connection[tuple[object, ...]],
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("UPDATE ai.documents SET eligibility_status='PRIVATE'")


@pytest.mark.parametrize("scope", ["place", "source"])
def test_revoked_places_and_sources_are_not_retrieved(
    search_case: SearchCase, dsn: str, scope: str,
) -> None:
    from onmaru_ai.corpus.revocation import RevocationEvent, RevocationLedger

    # Fresh isolated fixture heartbeat is explicit; it is never auto-refreshed.
    now = datetime.now(UTC)
    event = (
        RevocationEvent.place(1, UUID("10000000-0000-0000-0000-000000000001"), "PRIVATE", now)
        if scope == "place" else
        RevocationEvent.source_revision(
            1, "TOUR_API", "p-tourapi-bukchon", "fixture-r1", "PRIVATE", now,
        )
    )
    RevocationLedger(dsn).apply((event,), heartbeat_sequence=1, heartbeat_at=now)
    with search_case.store.snapshot() as snapshot:
        candidates = LexicalSearchAdapter(PostgresLexicalChunkRepository()).search(
            _lexical_request(snapshot), snapshot,
        )
        assert snapshot.versions.source_revocation_sequence == 1
        assert all(c.place_id != "p-tourapi-bukchon" for c in candidates.candidates)


def test_pgvector_dense_route_filters_and_topk(search_case: SearchCase) -> None:
    with search_case.store.snapshot() as snapshot:
        result = _vector_searcher().search(
            snapshot,
            "북촌 한옥마을",
            filters=VectorSearchFilters(category_codes=frozenset({"HANOK"})),
            limit=20,
        )
    assert result
    assert result[0].source_id == "p-tourapi-bukchon"
    assert result[0].score >= result[-1].score
    assert len(result) <= 20


@pytest.mark.parametrize("mode", ["LEXICAL_ONLY", "DENSE_ONLY", "HYBRID"])
def test_search_router_executes_database_retrieval_modes(
    search_case: SearchCase, mode: str
) -> None:
    with search_case.store.snapshot() as snapshot:
        coordinator = HybridRetrievalCoordinator(
            lexical_searcher=LexicalSearchAdapter(PostgresLexicalChunkRepository()),
            dense_searcher=_vector_searcher(),
        )
        result = coordinator.execute(
            HybridSearchRequest(plan=_approved_plan(snapshot, mode)), snapshot
        )
    assert result.candidates
    if mode == "HYBRID":
        assert result.stage == "FUSION"
    else:
        assert result.stage == ("LEXICAL" if mode == "LEXICAL_ONLY" else "DENSE")


def test_postgres_routes_return_empty_for_hard_filter_miss(search_case: SearchCase) -> None:
    with search_case.store.snapshot() as snapshot:
        lexical = LexicalSearchAdapter(PostgresLexicalChunkRepository()).search(
            _lexical_request(snapshot, placeIds=("p-tourapi-missing",)), snapshot
        )
        dense = _vector_searcher().search(
            snapshot,
            "북촌 한옥마을",
            filters=VectorSearchFilters(place_ids=frozenset({"p-tourapi-missing"})),
        )
    assert not lexical.candidates
    assert not dense


def test_pgvector_query_dimension_mismatch_fails_closed(search_case: SearchCase) -> None:
    with (
        search_case.store.snapshot() as snapshot,
        pytest.raises(VectorSearchError, match="INVALID_VECTOR"),
    ):
        _vector_searcher(output_dimensions=3).search(snapshot, "북촌 한옥마을")
