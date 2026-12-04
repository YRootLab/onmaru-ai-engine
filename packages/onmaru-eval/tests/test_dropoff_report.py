"""Unit tests for evidence drop-off measurement report (Issue #125)."""
from __future__ import annotations

import json
from pathlib import Path


def test_evidence_dropoff_report_integrity() -> None:
    report_path = Path("evals/reports/evidence-stage-dropoff-report.json")
    assert report_path.exists(), "Dropoff report JSON must exist"

    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["schemaVersion"] == "ai-eval-dropoff-report.v1"
    assert data["totalQueries"] == 30

    stages = data["stageDropoff"]
    candidates = stages["searchCandidates"]["count"]
    ev_passed = stages["evidencePassed"]["count"]
    gen_passed = stages["generationPassed"]["count"]
    final_places = stages["finalPlaces"]["count"]

    assert candidates > 0
    assert candidates >= ev_passed >= gen_passed >= final_places

    # Verify rejection reasons
    reasons = data["evidenceRejectionReasons"]
    total_rejections = sum(r["count"] for r in reasons.values())
    expected_rejections = candidates - ev_passed
    assert total_rejections == expected_rejections

    # Verify P1 priority decisions
    priorities = data["p1Priorities"]
    assert len(priorities) == 3
    assert priorities[0]["issue"] == "#128"
    assert "A" in priorities[0]["title"]
