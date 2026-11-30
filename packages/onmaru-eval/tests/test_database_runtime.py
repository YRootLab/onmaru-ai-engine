from types import SimpleNamespace
from typing import cast

import pytest
from onmaru_eval.models import CaseExpected, EvaluationCase
from onmaru_eval.runners.e2e import E2ERunner

from onmaru_ai.contracts import ApprovedQueryPlan, Versions
from onmaru_ai.generation import GenerationInput
from onmaru_ai.storage.postgres import CorpusSnapshot


def test_request_versions_reach_actual_approved_plan() -> None:
    versions = Versions.model_validate({
        "corpusRevision": "isolated-db", "configHash": "sha256:" + "b" * 64,
        "questionDictionaryVersion": "questions-1", "sourceRevocationSequence": 0,
    })
    seen: list[Versions] = []

    def load(case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
        seen.append(approved.versions)
        raise ValueError("stop before generation")

    runner = E2ERunner(request_versions=versions, generation_input_loader=load)
    result = runner.run_case(EvaluationCase(
        id="db", query="서울 한옥 추천", expected=CaseExpected(),
    ))
    assert seen == [versions]
    assert not result.passed


def test_database_loader_has_no_dsn_configuration() -> None:
    from onmaru_eval.database import SnapshotGenerationLoader

    with pytest.raises(TypeError):
        SnapshotGenerationLoader(**{"dsn": "postgresql://external/production"})  # type: ignore[arg-type]


@pytest.mark.parametrize("host,port,name", [
    ("db.internal", 5433, "onmaru_ai_eval"),
    ("127.0.0.1", 5432, "onmaru_ai_eval"),
    ("127.0.0.1", 5433, "production"),
])
def test_loader_refuses_non_harness_connection(host: str, port: int, name: str) -> None:
    from onmaru_eval.database import SnapshotGenerationLoader

    snapshot = cast(CorpusSnapshot, SimpleNamespace(connection=SimpleNamespace(
        info=SimpleNamespace(host=host, port=port, dbname=name, user="onmaru"),
    )))
    with pytest.raises(ValueError, match="Disposable loopback"):
        SnapshotGenerationLoader(snapshot)
