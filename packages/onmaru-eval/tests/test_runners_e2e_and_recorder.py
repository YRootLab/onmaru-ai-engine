"""Unit tests for Retrieval, E2E, Dialog runners and LLM recorder (Issue #122)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from onmaru_eval.cli import main
from onmaru_eval.llm.recorder import (
    LLMRecorder,
    compute_llm_cache_key,
)
from onmaru_eval.models import (
    CaseExpected,
    EvaluationCase,
)
from onmaru_eval.runners.dialog import DialogRunner
from onmaru_eval.runners.e2e import E2ERunner
from onmaru_eval.runners.retrieval import RetrievalRunner

from onmaru_ai.query.dictionary import CatalogEntry


def test_llm_cache_key_determinism() -> None:
    key1 = compute_llm_cache_key("v1", "gemini-2.5-flash", "schema.v1", {"query": "한옥 추천"})
    key2 = compute_llm_cache_key("v1", "gemini-2.5-flash", "schema.v1", {"query": "한옥 추천"})
    assert key1 == key2
    assert len(key1) == 64


def test_llm_recorder_playback_and_record(tmp_path: Path) -> None:
    cassette_path = tmp_path / "cassette.json"
    recorder = LLMRecorder(cassette_path=cassette_path, mode="RECORD_UPDATE")

    payload = {"query": "경복궁 주소"}
    response = {"text": "서울 종로구 사직로 161"}

    key = recorder.record_response("v1", "model-1", "schema.v1", payload, response)
    recorder.save()

    assert cassette_path.exists()
    saved_data = json.loads(cassette_path.read_text(encoding="utf-8"))
    assert key in saved_data["recordings"]

    # Playback mode test
    player = LLMRecorder(cassette_path=cassette_path, mode="PLAYBACK_ONLY")
    retrieved = player.get_response("v1", "model-1", "schema.v1", payload)
    assert retrieved == response

    # Offline replay cannot silently continue without its recorded response.
    with pytest.raises(KeyError):
        player.get_response("v1", "model-1", "schema.v1", {"query": "다른 질문"})


def test_retrieval_runner_recall_and_ndcg() -> None:
    catalog = (
        CatalogEntry(code="p1", kind="PLACE", display_label="경복궁"),
        CatalogEntry(code="p2", kind="PLACE", display_label="창덕궁"),
        CatalogEntry(code="p3", kind="PLACE", display_label="북촌한옥마을"),
    )
    runner = RetrievalRunner(catalog=catalog)

    case = EvaluationCase(
        id="retrieval-test-1",
        query="경복궁 가고 싶어",
        expected=CaseExpected(
            status="INTERPRETED",
            route="HYBRID",
            expectedPlaces=(
                {"placeId": "p1", "tier": "TIER_1"},
                {"placeId": "p2", "tier": "TIER_2"},
            ),
        ),
        isAnswerable=True,
    )

    result = runner.run_case(case)
    assert result.passed is True
    assert result.outcome == "ANSWERED"
    assert result.observed["recallAt10"] > 0.0
    assert result.observed["ndcgAt10"] > 0.0


def test_e2e_runner_execution() -> None:
    catalog = (
        CatalogEntry(code="SEOUL", kind="REGION", display_label="서울", synonyms=("서울시",)),
        CatalogEntry(code="p1", kind="PLACE", display_label="경복궁", region_code="SEOUL"),
    )
    runner = E2ERunner(catalog=catalog)

    case = EvaluationCase(
        id="e2e-test-1",
        query="서울 경복궁 주소 알려줘",
        expected=CaseExpected(
            status="INTERPRETED",
            route="SQL_ONLY",
            targets=("p1",),
        ),
        isAnswerable=True,
    )

    result = runner.run_case(case)
    assert result.passed is False
    assert result.outcome == "ERROR"
    assert result.observed["grounded"] is False
    assert result.observed["latencyMs"] >= 0.0
    assert result.observed["constraintViolated"] is False


def test_dialog_runner_multiturn() -> None:
    catalog = (
        CatalogEntry(code="SEOUL", kind="REGION", display_label="서울", synonyms=("서울시",)),
        CatalogEntry(code="p1", kind="PLACE", display_label="경복궁", region_code="SEOUL"),
        CatalogEntry(code="p2", kind="PLACE", display_label="덕수궁", region_code="SEOUL"),
    )
    runner = DialogRunner(catalog=catalog)

    scenario_case = EvaluationCase(
        id="dialog-scenario-1",
        query="다회 대화 시나리오",
        context={
            "initialContext": {"regionCode": "SEOUL"},
            "turns": [
                {"role": "user", "query": "서울 경복궁 주소"},
                {"role": "assistant", "query": "경복궁 주소는 서울 종로구입니다."},
                {"role": "user", "query": "거기 말고 덕수궁 주소"},
            ],
        },
        expected=CaseExpected(status="INTERPRETED", route="SQL_ONLY"),
        isAnswerable=True,
    )

    result = runner.run_case(scenario_case)
    assert result.passed is True
    assert result.observed["turnCount"] == 3


def test_cli_runners_all_flag(tmp_path: Path) -> None:
    rep_path = tmp_path / "full_rep.json"
    exit_code = main(
        [
            "run",
            "--suite",
            "pr",
            "--runners",
            "all",
            "--output",
            str(rep_path),
            "--no-gate",
        ]
    )
    assert exit_code == 1  # Missing runtime inputs must fail even with --no-gate.
    assert rep_path.exists()
    data = json.loads(rep_path.read_text(encoding="utf-8"))
    assert "retrieval" in data["runners"]
    assert "e2e" in data["runners"]
    assert "dialog" in data["runners"]
