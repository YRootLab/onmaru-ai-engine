"""Only the live public gate receives credentials. No raw recordings leave the job."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts import nightly_public as gate

KEY = "ONMARU_SECRET_GEMINI_API_KEY_CURRENT"


@pytest.mark.parametrize("mode", ["missing", "error", "no_file", "different", "ok"])
def test_public_gate(
    mode: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["gate", str(output)])
    monkeypatch.setenv(KEY, "  " if mode == "missing" else "fake-sensitive-key")
    dialog = tmp_path / "dialog.json"
    dialog.write_text(
        json.dumps(
            {
                "passed": True,
                "cases": [{"passed": True, "generation_turns": 2, "grounded_generation_turns": 2}],
            }
        )
    )
    monkeypatch.setenv("DIALOG_REPORT", str(dialog))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    calls = []

    def evaluate(key: str, path: Path, live: bool) -> list[dict[str, Any]]:
        calls.append(live)
        if mode == "error":
            raise ValueError(key)
        if live and mode != "no_file":
            path.write_text("recording")
        return [{"value": mode == "different" and live}]

    monkeypatch.setattr(gate, "evaluate", evaluate)
    assert gate.main() == (0 if mode == "ok" else 2 if mode == "missing" else 1)
    assert calls == (
        [] if mode == "missing" else [True] if mode in {"error", "no_file"} else [True, False]
    )
    report = output.read_text()
    assert (json.loads(report)["status"] == "PUBLIC_REPLAY_PASSED") == (mode == "ok")
    assert "fake-sensitive-key" not in report + capsys.readouterr().out


def test_nightly_workflow_restricts_credentials_and_artifacts() -> None:
    job = yaml.safe_load(Path(".github/workflows/eval-nightly.yml").read_text())["jobs"][
        "nightly-eval"
    ]
    assert "env" not in job
    steps = job["steps"]
    assert [s for s in steps if KEY in s.get("env", {})] == [steps[-2]]
    assert (
        steps[-2]["run"]
        .strip()
        .endswith('scripts/nightly_public.py "$RUNNER_TEMP/nightly-diagnostic.json"')
    )
    assert steps[-1]["with"]["path"] == "${{ runner.temp }}/nightly-diagnostic.json"


def test_nightly_public_dialog_requires_every_generated_turn_grounded() -> None:
    case = {"passed": True, "generation_turns": 2, "grounded_generation_turns": 2}
    report = {"passed": True, "cases": [case]}
    assert gate.dialog_counts(report) == (2, 2)
    for total, grounded in [(0, 0), (2, 1)]:
        case.update(generation_turns=total, grounded_generation_turns=grounded)
        with pytest.raises(ValueError):
            gate.dialog_counts(report)
