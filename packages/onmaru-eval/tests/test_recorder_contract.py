"""Strict offline replay and nested response ownership regressions."""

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
    writer.record_response("p", "m", "s", {}, response)
    response["items"][0]["text"] = "mutated"
    writer.save()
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
