"""Strict offline replay and nested response ownership regressions."""

import json
from pathlib import Path

import pytest
from onmaru_eval.llm.recorder import LLMRecorder, compute_llm_cache_key


def test_playback_missing_key_fails(tmp_path: Path) -> None:
    player = LLMRecorder(tmp_path / "missing.json")
    with pytest.raises(KeyError):
        player.get_response("p", "m", "s", {})
    with pytest.raises(PermissionError):
        player.record_response("p", "m", "s", {}, {})
    assert not (tmp_path / "missing.json").exists()


def test_nested_ownership_at_record_and_playback(tmp_path: Path) -> None:
    path = tmp_path / "cassette.json"
    writer = LLMRecorder(path, mode="RECORD_UPDATE")
    response = {"items": [{"text": "public fixture"}]}
    metadata = {"versions": [{"schema": "s"}]}
    writer.record_response("p", "m", "s", {}, response, metadata=metadata)
    response["items"][0]["text"] = "mutated"
    metadata["versions"][0]["schema"] = "mutated"
    writer.save()
    saved = json.loads(path.read_text(encoding="utf-8"))
    key = compute_llm_cache_key("p", "m", "s", {})
    assert saved["recordings"][key]["metadata"] == {"versions": [{"schema": "s"}]}
    player = LLMRecorder(path)
    first = player.get_response("p", "m", "s", {})
    assert first is not None
    first["items"][0]["text"] = "another mutation"
    assert player.get_response("p", "m", "s", {}) == {
        "items": [{"text": "public fixture"}],
    }


def test_version_fields_have_unambiguous_boundaries() -> None:
    assert compute_llm_cache_key("p:m", "n", "s", {}) != compute_llm_cache_key(
        "p", "m:n", "s", {},
    )
