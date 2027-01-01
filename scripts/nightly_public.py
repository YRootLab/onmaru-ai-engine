"""Record and immediately replay only the reviewed public E2E fixture."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

from onmaru_eval.llm.recorder import LLMRecorder
from onmaru_eval.llm.transport import CassetteGeminiTransport
from onmaru_eval.models import EvaluationCase
from onmaru_eval.offline import OfflineRuntime
from onmaru_eval.runners.e2e import E2ERunner
from onmaru_eval.suites import load_suite_cases

from onmaru_ai.contracts import ApprovedQueryPlan
from onmaru_ai.generation import GenerationInput
from onmaru_ai.providers.gemini.transport import HttpxGeminiTransport

MODEL = "gemini-3.5-flash-lite"
ROOT = Path(__file__).resolve().parents[1] / "packages/onmaru-eval/fixtures/offline"


def evaluate(key: str, path: Path, live: bool) -> list[dict[str, object]]:
    fixture = OfflineRuntime.model_validate_json((ROOT / "runtime.json").read_text())
    cases = load_suite_cases(input_path=ROOT / "cases.json")
    if not fixture.publicFixture or len(cases) != 3 or not key.strip():
        raise ValueError("Invalid configuration")

    def load(case: EvaluationCase, approved: ApprovedQueryPlan) -> GenerationInput:
        data = fixture.inputs[case.id]
        if approved != data.approved_plan:
            raise ValueError("Invalid approval")
        return data

    transport = CassetteGeminiTransport(
        LLMRecorder(path, mode="RECORD_UPDATE" if live else "PLAYBACK_ONLY"),
        live=HttpxGeminiTransport() if live else None,
        public_fixture=True,
    )
    runner = E2ERunner(
        generation_input_loader=load,
        transport=transport,
        model_name=MODEL,
        generation_timeout=30,
        api_key=key if live else "offline-evaluation-only",
    )
    results = [runner.run_case(case) for case in cases]
    if not all(r.passed for r in results) or results[0].observed.get("grounded") is not True:
        raise ValueError("Evaluation failed")
    return [{k: v for k, v in r.observed.items() if k != "latencyMs"} for r in results]


def main() -> int:
    start = time.monotonic()
    key = os.environ.get("ONMARU_SECRET_GEMINI_API_KEY_CURRENT", "").strip()
    status = "MISSING_REQUIRED_SECRET" if not key else "EVALUATION_FAILED"
    try:
        if key:
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "record.json"
                observed = evaluate(key, path, True)
                if path.is_file() and observed == evaluate("offline", path, False):
                    status = "PUBLIC_REPLAY_PASSED"
    except Exception:
        pass  # Provider errors may contain sensitive information.
    report = {
        "model": MODEL,
        "status": status,
        "scope": "public-fixture",
        "durationMs": round((time.monotonic() - start) * 1000),
    }
    Path(sys.argv[1]).write_text(json.dumps(report) + "\n")
    print(json.dumps(report))
    return 0 if status == "PUBLIC_REPLAY_PASSED" else 2 if not key else 1


if __name__ == "__main__":
    raise SystemExit(main())
