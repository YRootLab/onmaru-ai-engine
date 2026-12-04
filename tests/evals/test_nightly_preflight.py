from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "scripts" / "nightly_preflight.py"
WORKFLOW = ROOT / ".github" / "workflows" / "eval-nightly.yml"


def run_preflight(tmp_path: Path, **env: str) -> subprocess.CompletedProcess[str]:
    status = tmp_path / "status.json"
    merged = {"PATH": "/usr/bin:/bin", **env}
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--status", str(status)],
        env=merged,
        text=True,
        capture_output=True,
        check=False,
    )


def test_missing_and_blank_secret_fail_without_secret_or_runtime(tmp_path: Path) -> None:
    for value in (None, "", "   "):
        env = {} if value is None else {"ONMARU_SECRET_GEMINI_API_KEY_CURRENT": value}
        result = run_preflight(tmp_path, **env)
        assert result.returncode == 2
        assert "MISSING_REQUIRED_SECRET" in result.stdout
        assert "gemini" not in result.stdout.lower()
        status = json.loads((tmp_path / "status.json").read_text())
        assert status == {
            "schemaVersion": "nightly-diagnostic.v1",
            "status": "MISSING_REQUIRED_SECRET",
        }


def test_fake_secret_still_fails_closed_when_runtime_is_unconfigured(tmp_path: Path) -> None:
    result = run_preflight(
        tmp_path,
        ONMARU_SECRET_GEMINI_API_KEY_CURRENT="fake-for-pr",
    )
    assert result.returncode == 3
    assert result.stdout.strip() == "RUNTIME_NOT_CONFIGURED"
    assert json.loads((tmp_path / "status.json").read_text())["status"] == "RUNTIME_NOT_CONFIGURED"


def test_workflow_has_no_hidden_success_or_stale_report_path() -> None:
    text = WORKFLOW.read_text()
    assert "|| true" not in text
    assert "onmaru-eval run" not in text
    assert "sleep 3" not in text
    assert "nightly-diagnostic.json" in text
    assert "if: always()" in text
    assert "onmaru-eval-nightly-report" not in text


def run_workflow_preflight(
    tmp_path: Path, *, command_exit: int | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    steps = workflow["jobs"]["nightly-eval"]["steps"]
    command = next(step["run"] for step in steps if step.get("id") == "preflight")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python").symlink_to(sys.executable)
    cwd = ROOT
    if command_exit is not None:
        # Simulate an interpreter/preflight failure before it writes a diagnostic.
        cwd = tmp_path
        (cwd / "scripts").mkdir()
        (cwd / "scripts" / "nightly_preflight.py").write_text(
            f"raise SystemExit({command_exit})\n"
        )
    bash = shutil.which("bash")
    assert bash is not None
    return subprocess.run(
        [bash, "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", command],
        cwd=cwd,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), **(env or {})},
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.mark.parametrize("secret", [None, "", " \t\n", "fake-workflow-secret"])
def test_workflow_propagates_real_preflight_failure(tmp_path: Path, secret: str | None) -> None:
    env = {} if secret is None else {"ONMARU_SECRET_GEMINI_API_KEY_CURRENT": secret}
    result = run_workflow_preflight(tmp_path, env=env)
    expected_code = 3 if secret and secret.strip() else 2
    assert result.returncode == expected_code
    diagnostic = tmp_path / "nightly-diagnostic.json"
    expected_status = "RUNTIME_NOT_CONFIGURED" if expected_code == 3 else "MISSING_REQUIRED_SECRET"
    assert json.loads(diagnostic.read_text()) == {
        "schemaVersion": "nightly-diagnostic.v1",
        "status": expected_status,
    }
    assert "fake-workflow-secret" not in result.stdout + result.stderr + diagnostic.read_text()


@pytest.mark.parametrize("command_exit, expected_exit", [(0, 1), (7, 7), (127, 127)])
def test_workflow_rejects_unexpected_success_and_discards_stale_diagnostic(
    tmp_path: Path, command_exit: int, expected_exit: int
) -> None:
    diagnostic = tmp_path / "nightly-diagnostic.json"
    diagnostic.write_text('{"schemaVersion":"nightly-diagnostic.v1","status":"OLD"}\n')
    result = run_workflow_preflight(tmp_path, command_exit=command_exit)
    assert result.returncode == expected_exit
    assert not diagnostic.exists(), "a failed invocation must not publish an older diagnostic"
