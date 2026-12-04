import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from onmaru_eval.cli import main

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/offline"


@pytest.fixture
def public_bundle(tmp_path: Path) -> tuple[Path, Path]:
    for name in ("dialog-cases.json", "dialog-runtime.json", "dialog-cassette.json"):
        shutil.copyfile(FIXTURES / name, tmp_path / name)
    return tmp_path / "dialog-cases.json", tmp_path / "dialog-runtime.json"


@pytest.fixture(autouse=True)
def forbid_http(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Dialog CLI must not dispatch HTTP")

    monkeypatch.setattr(httpx.Client, "send", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)


def arguments(paths: tuple[Path, Path], output: Path) -> list[str]:
    return [
        "dialog",
        "--scenario",
        str(paths[0]),
        "--offline-runtime",
        str(paths[1]),
        "--output",
        str(output),
    ]


def test_public_dialog_cli_is_deterministic_and_phased(public_bundle: tuple[Path, Path]) -> None:
    output = public_bundle[0].parent / "report.json"
    assert main(arguments(public_bundle, output)) == 0
    first = output.read_bytes()
    assert main(arguments(public_bundle, output)) == 0
    assert output.read_bytes() == first
    report = json.loads(first)
    assert report["backend"] == "PUBLIC_OFFLINE"
    case = report["cases"][0]
    counts = (case["generation_turns"], case["plan_only_turns"], case["grounded_generation_turns"])
    assert counts == (2, 1, 2)
    assert case["context"]["last_results"][0]["place_id"] == "p-tourapi-jeonju"
    assert all("latencyMs" not in turn["observed"] for turn in case["turns"])


@pytest.mark.parametrize("expected", [
    {"resultPlaceIds": ["wrong-place"], "grounded": True},
    {"resultPlaceIds": ["p-tourapi-bukchon"], "grounded": False},
])
def test_generated_expectations_only_judge_actual_results(
    public_bundle: tuple[Path, Path], expected: dict[str, Any],
) -> None:
    output = public_bundle[0].parent / "result-report.json"
    assert main(arguments(public_bundle, output)) == 0
    baseline = json.loads(output.read_text())["cases"][0]
    payload = json.loads(public_bundle[0].read_text())
    payload["cases"][0]["turns"][0]["expected"] = expected
    public_bundle[0].write_text(json.dumps(payload))
    assert main(arguments(public_bundle, output)) == 1
    failed = json.loads(output.read_text())["cases"][0]
    assert failed["error"] == "EXPECTATION_MISMATCH"
    assert failed["context"] == baseline["context"]
    assert failed["grounded_generation_turns"] == baseline["grounded_generation_turns"] == 2
    for before, after in zip(baseline["turns"], failed["turns"], strict=True):
        assert before["observed"] == after["observed"]
        assert before["context_after"] == after["context_after"]
    assert failed["turns"][0]["expectation_matched"] is False


@pytest.mark.parametrize("places", [["p-tourapi-jeonju"], []])
def test_plan_only_cannot_satisfy_generated_place_expectation(
    public_bundle: tuple[Path, Path], places: list[str],
) -> None:
    output = public_bundle[0].parent / "plan-report.json"
    payload = json.loads(public_bundle[0].read_text())
    payload["cases"][0]["turns"][2]["expected"] = {
        "resultPlaceIds": places,
    }
    public_bundle[0].write_text(json.dumps(payload))
    assert main(arguments(public_bundle, output)) == 1
    report = json.loads(output.read_text())["cases"][0]
    assert report["error"] == "EXPECTATION_MISMATCH"
    assert report["turns"][2]["expectation_matched"] is False
    assert report["grounded_generation_turns"] == 2


@pytest.mark.parametrize(
    "fault",
    [
        "public-cases",
        "public-runtime",
        "unknown",
        "dsn",
        "model",
        "secret",
        "live",
        "factory",
        "missing-input",
        "extra-input",
        "missing-cassette",
        "empty-cassette",
        "version",
        "approval",
        "revoked-second",
        "span-second",
        "authority",
        "expected",
        "duplicate-case",
        "duplicate-turn",
        "duplicate-json-cases",
        "duplicate-json-runtime",
        "escape",
        "absolute",
        "cassette-symlink",
        "scenario-symlink",
        "runtime-symlink",
    ],
)
def test_dialog_cli_failure_is_nonzero(
    public_bundle: tuple[Path, Path],
    fault: str,
) -> None:
    source, runtime = public_bundle
    cases: dict[str, Any] = json.loads(source.read_text())
    config: dict[str, Any] = json.loads(runtime.read_text())
    ids = list(config["inputs"])
    if fault == "public-cases":
        cases["publicFixture"] = False
    elif fault == "public-runtime":
        config["publicFixture"] = False
    elif fault in {"unknown", "dsn", "model", "secret", "live", "factory"}:
        config[fault] = "forbidden"
    elif fault == "missing-input":
        config["inputs"].pop(ids[1])
    elif fault == "extra-input":
        config["inputs"]["extra"] = config["inputs"][ids[0]]
    elif fault == "missing-cassette":
        config["cassette"] = "missing.json"
    elif fault == "empty-cassette":
        (runtime.parent / config["cassette"]).write_text("{}")
    elif fault == "version":
        config["inputs"][ids[0]]["currentVersions"]["corpusRevision"] = "wrong"
    elif fault == "approval":
        config["inputs"][ids[0]]["approvedPlan"]["approvedPlanHash"] = "sha256:" + "b" * 64
    elif fault == "revoked-second":
        config["inputs"][ids[1]]["revokedSources"] = [
            {
                "sourceId": "p-tourapi-jeonju",
                "sourceRevision": "fixture-r1",
            }
        ]
    elif fault == "span-second":
        config["inputs"][ids[1]]["evidenceSet"]["evidence"][0]["startOffset"] = 1
    elif fault == "authority":
        cases["cases"][0]["authorityBounds"]["filters"]["placeIds"] = ["outside"]
    elif fault == "expected":
        cases["cases"][0]["turns"][0]["expected"] = {"targets": ["fixture-only"]}
    elif fault == "duplicate-case":
        cases["cases"].append(cases["cases"][0])
    elif fault == "duplicate-turn":
        cases["cases"][0]["turns"] = [
            {"query": "한적한 장소 추천", "stage": "PLAN_ONLY", "turnId": "same"},
            {"query": "한적한 장소 추천", "stage": "PLAN_ONLY", "turnId": "same"},
        ]
        config["inputs"] = {}
    elif fault in {"escape", "absolute"}:
        outside = runtime.parent.parent / f"{runtime.parent.name}-cassette.json"
        shutil.copyfile(runtime.parent / config["cassette"], outside)
        config["cassette"] = str(outside) if fault == "absolute" else f"../{outside.name}"
    elif fault == "cassette-symlink":
        link = runtime.parent / "link.json"
        link.symlink_to(runtime.parent / config["cassette"])
        config["cassette"] = link.name
    source.write_text(json.dumps(cases, ensure_ascii=False))
    runtime.write_text(json.dumps(config, ensure_ascii=False))
    if fault.startswith("duplicate-json"):
        target = source if fault.endswith("cases") else runtime
        target.write_text(
            target.read_text().replace(
                '"publicFixture": true',
                '"publicFixture": true, "publicFixture": true',
                1,
            )
        )
    if fault in {"scenario-symlink", "runtime-symlink"}:
        target = source if fault == "scenario-symlink" else runtime
        link = target.parent / "input-link.json"
        link.symlink_to(target)
        public_bundle = (link, runtime) if fault == "scenario-symlink" else (source, link)
    output = source.parent / "failure.json"
    assert main(arguments(public_bundle, output)) == 1
    report = json.loads(output.read_text())
    assert report["passed"] is False
    if fault in {"revoked-second", "span-second"}:
        assert report["cases"][0]["grounded_generation_turns"] == 1
        assert report["cases"][0]["context"]["last_results"][0]["place_id"] == "p-tourapi-bukchon"
    if fault == "expected":
        assert report["cases"][0]["grounded_generation_turns"] == 2
        assert report["cases"][0]["context"]["last_results"][0]["place_id"] == "p-tourapi-jeonju"


@pytest.mark.parametrize("fault", [
    "normal", "bound", "missing", "revoked", "schema", "version", "result-expectation",
])
def test_subprocess_cli_exit_and_network_zero(
    public_bundle: tuple[Path, Path],
    fault: str,
) -> None:
    if fault == "result-expectation":
        payload = json.loads(public_bundle[0].read_text())
        payload["cases"][0]["turns"][0]["expected"] = {"resultPlaceIds": ["wrong-place"]}
        public_bundle[0].write_text(json.dumps(payload))
    if fault == "schema":
        public_bundle[0].write_text('{"schemaVersion":"unknown"}')
    if fault == "version":
        config = json.loads(public_bundle[1].read_text())
        config["requestVersions"]["corpusRevision"] = "changed"
        public_bundle[1].write_text(json.dumps(config))
    if fault == "missing":
        (public_bundle[0].parent / "dialog-cassette.json").write_text("{}")
    if fault == "revoked":
        config = json.loads(public_bundle[1].read_text())
        data = config["inputs"][next(iter(config["inputs"]))]
        data["revokedSources"] = [{"sourceId": "p-tourapi-bukchon", "sourceRevision": "fixture-r1"}]
        public_bundle[1].write_text(json.dumps(config))
    output = public_bundle[0].parent / "subprocess.json"
    marker = public_bundle[0].parent / "network-used"
    code = (
        "import sys,httpx; from pathlib import Path; from onmaru_eval.cli import main\n"
        "marker=Path(sys.argv.pop(1))\n"
        "def forbid(*a,**k):\n marker.write_text('attempted')\n"
        " raise RuntimeError('HTTP forbidden')\n"
        "httpx.Client.send=forbid; httpx.AsyncClient.send=forbid\n"
        "sys.exit(main())\n"
    )
    args = arguments(public_bundle, output)
    if fault == "bound":
        args += ["--max-turns", "1"]
    result = subprocess.run(
        [sys.executable, "-c", code, str(marker), *args], capture_output=True, text=True, timeout=20
    )
    assert result.returncode == (0 if fault == "normal" else 1), result.stderr
    assert not marker.exists()
    assert json.loads(output.read_text())["passed"] == (fault == "normal")
    if fault == "result-expectation":
        report = json.loads(output.read_text())["cases"][0]
        assert report["error"] == "EXPECTATION_MISMATCH"
        assert report["grounded_generation_turns"] == 2


def test_dialog_command_fails_closed_on_invalid_scenario(tmp_path: Path) -> None:
    source = tmp_path / "invalid.json"
    source.write_text('{"schemaVersion":"unknown"}')
    assert main(["dialog", "--scenario", str(source)]) == 1


def test_public_cli_reads_only_its_explicit_cassette(
    public_bundle: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from onmaru_eval.llm.recorder import CassetteMode, LLMRecorder

    original = LLMRecorder.__init__

    def checked(
        self: LLMRecorder,
        cassette_path: str | Path | None = None,
        mode: CassetteMode = "PLAYBACK_ONLY",
    ) -> None:
        assert cassette_path is not None, "Closed CLI must not read an unrelated default cassette"
        original(self, cassette_path, mode)

    monkeypatch.setattr(LLMRecorder, "__init__", checked)
    assert main(arguments(public_bundle, public_bundle[0].parent / "explicit.json")) == 0


def test_environment_cannot_select_db_or_factory(
    public_bundle: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import psycopg

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Public offline CLI must not connect to any database")

    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setenv("ONMARU_TEST_POSTGRES_DSN", "postgresql://unused.invalid/forbidden")
    monkeypatch.setenv("ONMARU_DIALOG_FACTORY", "forbidden.factory")
    output = public_bundle[0].parent / "environment.json"
    assert main(arguments(public_bundle, output)) == 0
    assert json.loads(output.read_text())["backend"] == "PUBLIC_OFFLINE"


def test_hook_still_requires_public_schema_and_exclusive_boundary(
    public_bundle: tuple[Path, Path],
) -> None:
    from unittest.mock import Mock

    from onmaru_eval.dialog_cli import DialogRuntimeHook

    factory = Mock(side_effect=AssertionError("Must not construct runtime"))
    hook = DialogRuntimeHook(factory)
    source, runtime = public_bundle
    payload = json.loads(source.read_text())
    payload["publicFixture"] = False
    source.write_text(json.dumps(payload))
    assert main(["dialog", "--scenario", str(source)], dialog_hook=hook) == 1
    payload["publicFixture"] = True
    source.write_text(json.dumps(payload))
    assert (
        main(
            ["dialog", "--scenario", str(source), "--offline-runtime", str(runtime)],
            dialog_hook=hook,
        )
        == 1
    )
    factory.assert_not_called()
    with pytest.raises(ValueError):
        DialogRuntimeHook("forbidden.factory")  # type: ignore[arg-type]


def test_global_turn_key_collision_is_rejected(public_bundle: tuple[Path, Path]) -> None:
    source, runtime = public_bundle
    payload = json.loads(source.read_text())
    payload["cases"] = [
        {
            "id": "a-b",
            "turns": [{"turnId": "c", "stage": "PLAN_ONLY", "query": "한적한 장소 추천"}],
        },
        {
            "id": "a",
            "turns": [{"turnId": "b-c", "stage": "PLAN_ONLY", "query": "한적한 장소 추천"}],
        },
    ]
    config = json.loads(runtime.read_text())
    config["inputs"] = {}
    source.write_text(json.dumps(payload))
    runtime.write_text(json.dumps(config))
    assert main(arguments(public_bundle, source.parent / "collision.json")) == 1


def test_clarification_cli_bound_and_plan_only_reporting(public_bundle: tuple[Path, Path]) -> None:
    source, runtime = public_bundle
    payload = json.loads(source.read_text())
    payload["cases"][0]["turns"] = [
        {"turnId": "1", "stage": "PLAN_ONLY", "query": "세 번째 곳 설명"},
        {"turnId": "2", "stage": "PLAN_ONLY", "query": "세 번째 곳 설명"},
    ]
    config = json.loads(runtime.read_text())
    config["inputs"] = {}
    source.write_text(json.dumps(payload))
    runtime.write_text(json.dumps(config))
    output = source.parent / "clarification.json"
    assert main(arguments(public_bundle, output) + ["--max-clarifications", "1"]) == 1
    report = json.loads(output.read_text())["cases"][0]
    assert report["error"] == "CLARIFICATION_LIMIT"
    assert report["generation_turns"] == report["grounded_generation_turns"] == 0
    assert report["plan_only_turns"] == 2
    assert all(t["observed"]["clarification"]["round"] == 1 for t in report["turns"])
