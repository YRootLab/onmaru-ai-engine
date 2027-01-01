"""Offline runtime configuration is explicit and fails closed."""

import json
import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest
from onmaru_eval.cli import main


def test_missing_offline_config_is_nonzero(tmp_path: Path) -> None:
    assert main(["run", "--runners", "e2e", "--offline-runtime",
                 str(tmp_path / "missing.json")]) == 1


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("Offline CLI must never dispatch HTTP")
    monkeypatch.setattr(httpx.AsyncClient, "post", forbidden)


def setup_fixture(tmp_path: Path) -> Path:
    source = Path(__file__).resolve().parents[1] / "fixtures/offline"
    target = tmp_path / "public"
    shutil.copytree(source, target)
    return target


def command(root: Path) -> list[str]:
    return ["run", "--suite", "pr", "--runners", "e2e", "--input",
            str(root / "cases.json"), "--offline-runtime", str(root / "runtime.json"),
            "--output", str(root / "report.json")]


def test_public_cli_generates_and_replays_without_gate_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = setup_fixture(tmp_path)
    original = (root / "cassette.json").read_bytes()
    monkeypatch.chdir(tmp_path)
    assert main(command(root)) == 0
    first = json.loads((root / "report.json").read_text())
    assert first["gate"]["passed"] is True
    results = first["runners"]["e2e"]["results"]
    assert results[0]["observed"]["grounded"] is True
    assert results[0]["observed"]["proposal"]["places"]
    assert first["metrics"]["safetyViolationRate"]["denominator"] == 1
    assert main(command(root)) == 0
    second = json.loads((root / "report.json").read_text())
    # Only wall time and measured durations may differ across identical replays.
    for report in (first, second):
        report.pop("timestamp")
        for result in report["runners"]["e2e"]["results"]:
            result["observed"].pop("latencyMs")
    assert first == second
    assert (root / "cassette.json").read_bytes() == original


@pytest.mark.parametrize("failure", [
    "malformed", "unknown-schema", "not-public", "duplicate-key", "duplicate-case",
    "missing-input", "wrong-approval", "missing-cassette", "empty-cassette", "escape",
])
def test_invalid_runtime_cli_is_nonzero_and_offline(tmp_path: Path, failure: str) -> None:
    root = setup_fixture(tmp_path)
    config_path = root / "runtime.json"
    config = json.loads(config_path.read_text())
    if failure == "malformed":
        config_path.write_text("{")
    elif failure == "duplicate-key":
        config_path.write_text(config_path.read_text().replace(
            '"inputs": {', '"inputs": {"duplicate": null, "duplicate": null,'))
    else:
        if failure == "unknown-schema":
            config["schemaVersion"] = "unknown"
        elif failure == "not-public":
            config["publicFixture"] = False
        elif failure == "duplicate-case":
            cases = json.loads((root / "cases.json").read_text())
            cases["items"].append(cases["items"][0])
            (root / "cases.json").write_text(json.dumps(cases))
        elif failure == "missing-input":
            config["inputs"] = {}
        elif failure == "wrong-approval":
            config["inputs"]["public-generation"]["approvedPlan"]["approvedPlanHash"] = (
                "sha256:" + "b" * 64)
        elif failure == "missing-cassette":
            (root / "cassette.json").unlink()
        elif failure == "empty-cassette":
            (root / "cassette.json").write_text('{"recordings": {}}')
        elif failure == "escape":
            config["cassette"] = "../outside.json"
        config_path.write_text(json.dumps(config))
    assert main(command(root)) == 1


def test_offline_configuration_cannot_be_silently_ignored(tmp_path: Path) -> None:
    root = setup_fixture(tmp_path)
    args = command(root)
    args[args.index("e2e")] = "plan"
    assert main(args) == 1
