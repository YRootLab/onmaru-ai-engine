"""Input builder for harness-owned snapshots; no connections, DSN, or environment reads."""

from onmaru_ai.contracts import ApprovedQueryPlan
from onmaru_ai.contracts.models import CandidateSet
from onmaru_ai.generation import GenerationInput
from onmaru_ai.generation.validation import validate_evidence
from onmaru_ai.retrieval.evidence import EvidenceSelector
from onmaru_ai.retrieval.lexical import (
    LexicalRequest,
    LexicalSearchAdapter,
    PostgresLexicalChunkRepository,
)
from onmaru_ai.storage.postgres import CorpusSnapshot
from onmaru_eval.models import EvaluationCase


class SnapshotGenerationLoader:
    """The disposable harness owns the snapshot context for the whole runner call."""

    def __init__(self, snapshot: CorpusSnapshot) -> None:
        info = snapshot.connection.info
        if (
            info.host != "127.0.0.1" or info.dbname != "onmaru_ai_eval"
            or info.user != "onmaru" or info.port == 5432
        ):
            raise ValueError("Disposable loopback evaluation snapshot required")
        self._snapshot = snapshot

    def __call__(self, case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
        del case  # Expected answers and scores never participate in retrieval.
        snapshot = self._snapshot
        if approved.versions != snapshot.versions:
            raise ValueError("CORPUS_SNAPSHOT_VERSION_MISMATCH")
        if (
            approved.approved_route != "LEXICAL_ONLY"
            or approved.approved_retrieval_mode != "LEXICAL_ONLY"
        ):
            raise ValueError("Only the isolated lexical evaluation route is supported")
        candidates = LexicalSearchAdapter(PostgresLexicalChunkRepository()).search(
            LexicalRequest.model_validate({
                "runId": approved.run_id, "planHash": approved.approved_plan_hash,
                "versions": approved.versions, "query": approved.semantic_query,
                "filters": approved.approved_filters, "indexVersion": "ko-bm25-v1",
            }), snapshot,
        )
        return _generation_input(snapshot, approved, candidates)


def _generation_input(
    snapshot: CorpusSnapshot, approved: ApprovedQueryPlan, candidates: CandidateSet,
) -> GenerationInput:
    evidence = EvidenceSelector().select_evidence(
        candidates,
        [item.model_dump() for item in candidates.candidates], snapshot=snapshot,
    )
    documents = {}
    facts = []
    for item in evidence.evidence:
        rows = snapshot.connection.execute(
            """SELECT d.normalized_text, f.fact_id, f.fact_text, f.kind,
                      f.support_type, f.time_scope, f.relation
                 FROM ai.chunks c JOIN ai.documents d USING (revision_id, document_id)
                 JOIN ai.reviewed_facts f USING (revision_id, chunk_id)
                WHERE c.revision_id=%s AND c.chunk_id=%s AND d.source_id=%s
                  AND d.source_revision=%s AND d.eligibility_status='PUBLIC'
                  AND f.review_status='APPROVED' AND f.place_id=%s
                  AND f.start_offset=%s AND f.end_offset=%s
                      AND d.source_id=f.place_id
                      AND f.start_offset>=c.start_offset AND f.end_offset<=c.end_offset
                      AND NOT EXISTS (SELECT 1 FROM ai.place_revocations p
                                       WHERE p.place_id=d.place_id)
                      AND NOT EXISTS (SELECT 1 FROM ai.source_revocations s
                        WHERE (s.source_type,s.source_id,s.source_revision)=
                              (d.source_type,d.source_id,d.source_revision))
                ORDER BY f.fact_id""",
            (snapshot.versions.corpus_revision, item.chunk_id, item.source_id,
             item.source_revision, item.place_id, item.start_offset, item.end_offset),
        ).fetchall()
        if not rows:
            raise ValueError("No reviewed source span for retrieved evidence")
        for row in rows:
            documents[(item.source_id, item.source_revision)] = {
                "sourceId": item.source_id, "sourceRevision": item.source_revision,
                "corpusRevision": snapshot.versions.corpus_revision,
                "text": row["normalized_text"],
            }
            facts.append({
                "factId": row["fact_id"], "placeId": item.place_id,
                "text": row["fact_text"], "kind": row["kind"],
                "supportType": row["support_type"], "timeScope": row["time_scope"],
                "relation": row["relation"], "evidenceIds": [item.evidence_id],
            })
    data = GenerationInput.model_validate({
        "operation": "RECOMMEND", "approvedPlan": approved, "evidenceSet": evidence,
        "currentVersions": snapshot.versions, "documents": list(documents.values()),
        "verifiedFacts": facts,
        "revokedSources": [
            {"sourceId": source, "sourceRevision": revision}
            for _, source, revision in snapshot.revoked_sources
        ],
    })
    validate_evidence(data)
    return data
