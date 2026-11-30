"""Dense/hybrid evaluation over trusted disposable snapshots, without live factories."""

from onmaru_ai.contracts import ApprovedQueryPlan, SourceRevision, validate_artifact
from onmaru_ai.generation import GenerationInput
from onmaru_ai.retrieval.hybrid import HybridRetrievalCoordinator, HybridSearchRequest
from onmaru_ai.storage.postgres import CorpusSnapshot
from onmaru_eval.database import _generation_input
from onmaru_eval.models import EvaluationCase


class RoutedSnapshotGenerationLoader:
    """The harness injects the production coordinator and owns its local embedding backend."""

    def __init__(
        self, snapshot: CorpusSnapshot, coordinator: HybridRetrievalCoordinator,
    ) -> None:
        info = snapshot.connection.info
        if (
            info.host != "127.0.0.1" or info.dbname != "onmaru_ai_eval"
            or info.user != "onmaru" or info.port == 5432
        ):
            raise ValueError("Disposable loopback evaluation snapshot required")
        self._snapshot = snapshot
        self._coordinator = coordinator

    def __call__(self, case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
        del case
        snapshot = self._snapshot
        if approved.versions != snapshot.versions:
            raise ValueError("CORPUS_SNAPSHOT_VERSION_MISMATCH")
        mode = approved.approved_retrieval_mode
        if mode not in {"DENSE_ONLY", "HYBRID"} or approved.approved_route != mode:
            raise ValueError("Only matching dense/hybrid evaluation routes are supported")
        candidates = self._coordinator.execute(
            HybridSearchRequest(plan=approved, allow_relaxation=False), snapshot,
        )
        if candidates.retrieval_status != "COMPLETE":
            raise ValueError("Evaluation requires COMPLETE retrieval")
        expected_stage = "DENSE" if mode == "DENSE_ONLY" else "FUSION"
        if candidates.stage != expected_stage:
            raise ValueError("RETRIEVAL_STAGE_MISMATCH")
        validate_artifact(
            candidates, approved, current_versions=snapshot.versions,
            revoked_sources=tuple(SourceRevision(source_id=source, source_revision=revision)
                                  for _, source, revision in snapshot.revoked_sources),
        )
        return _generation_input(snapshot, approved, candidates)
