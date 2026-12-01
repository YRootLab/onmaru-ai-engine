from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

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
