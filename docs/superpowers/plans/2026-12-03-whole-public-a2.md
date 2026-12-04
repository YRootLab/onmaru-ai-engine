# Whole public A2 implementation plan (#152)

> Execute inline with executing-plans and TDD in this existing issue worktree; no helper agents.

**Goal:** Attempt every public A2 user case through the strict disposable DB runtime and
make missing coverage, grounding, provenance changes and nondeterminism visible.

**Architecture:** Closed five-file inventory plus a snapshot-only offline runtime and
batch accountant. Existing production loaders, E2ERunner and RuntimeDialogRunner own
execution. Corpus-wide coverage diagnostics do not change quality gates.

**Tech stack:** Python 3.12, Pydantic, pytest, psycopg, PG17/pg_search0.27.0/vector0.8.6.

The dispatch authorizes public local corpus implementation and a verified draft PR,
without private corpus, credentials, live providers, production DB or deployment.
Approved spec: `docs/superpowers/specs/2026-12-03-whole-public-a2-design.md`,
commit `bc500d7`. The user explicitly approved the written spec via the coordinator.
Existing uncommitted WIP is preserved, reviewed and reconciled against that spec.

1. Pin the existing five A2 dataset bytes with a closed manifest. Inventory all 180
   single queries and 20 user turns in 10 dialogs. Record 20 assistant examples as
   excluded, never feed their text/contextState to execution. Generate eligibility
   from answerable and not clarificationNeeded: 127 singles + 19 user turns = 146.
   Do not reduce this denominator by route support, facts, snapshot size or cassettes.
2. Reuse the trusted disposable PG17/pg_search/vector snapshot and original
   migrations. A dedicated runtime constructs the actual lexical/routed loaders,
   production E2ERunner/EvidenceGenerator/GeminiAdapter and PLAYBACK_ONLY transport.
   It accepts no DSN/env/model/secret/live transport, and reports snapshot manifest,
   versions, source/fact/cassette hashes and actual retrieval/input traces.
3. Execute every single case and each dialog in source order. A dialog fails closed
   after an execution failure; dependent unexecuted turns remain explicit missing
   IDs in the original denominator. Unsupported operations/routes, missing reviewed
   spans and missing recordings are failures, never materialized fixture replacements.
4. Emit a deterministic report and nonzero result for failed/missing cases; remove
   latency only. Check the entire public A2 corpus twice against the same snapshot.
   The existing three-document synthetic snapshot is insufficient for this corpus:
   expected failures prove honest coverage accounting, not successful evaluation.
5. Verify inventory corruption/missing inputs, actual strict execution, provenance,
   deterministic replay and fail-closed paths. Run the offline suite, Ruff, mypy,
   existing PR baseline gate and strict DB lane. Open a draft referencing #152 and
   record exact missing corpus/grounding/recording/quality AC on the open issue.

## Task 1: Pinned inventory

Files: `evals/datasets/public-a2-manifest.json`,
`packages/onmaru-eval/src/onmaru_eval/whole_corpus.py`,
`packages/onmaru-eval/tests/test_whole_corpus.py`.
Interface: `load_public_a2(root: Path) -> PublicA2`; inventory holds single cases,
typed user-only dialogs, complete ID/eligibility lists and exact dataset hashes.

- [x] Add failing regressions for full 180+20 inventory, labels and missing/changed input.
- [x] Observe 6 failures before module creation; implement minimal inventory and manifest.
- [x] Run `uv run pytest packages/onmaru-eval/tests/test_whole_corpus.py -q`: 6 passed.
- [x] Extend coverage for duplicate IDs/keys/source turns, empty corpus, new unregistered
      dataset and ancestor symlink rejection; focused18 passed.
- [x] Inventory/tests are ready for the single implementation commit with the runtime/CLI.

## Task 2: Actual strict runtime and batch accounting

Files: `packages/onmaru-eval/src/onmaru_eval/corpus_runtime.py`,
`tests/storage/test_pg_search_route_integration.py`.
Interfaces: `SnapshotCorpusRuntime(snapshot, *, catalog, coordinator, cassette)`;
`run_public_a2(corpus: PublicA2, factory) -> dict[str, Any]` returns a deterministic
report with `exitCode`, provenance, traces, all result/missing IDs and fixed denominator.

- [x] Add strict full-public-A2 regression and observe failure before runtime module exists.
- [x] Implement WIP wrapper around actual snapshot loaders/PLAYBACK_ONLY generation.
- [x] Fix test harness schema preparation: storage fixture recreates only migration001;
      apply migration003 before runtime reads reviewed facts, as existing generation tests do.
- [x] Distinguish loader entry, supported retrieval attempt, generated input and grounding.
- [x] Exercise full A2 twice and assert report equality, 200 total, 146 eligible, explicit
      missing dependent turns, 3-document synthetic provenance and exit1 for missing coverage.
- [x] Exercise a supported real DB case with reviewed facts and fixed cassette; remove
      recording and change provenance to prove fail-closed without HTTP fallback.
- [x] Keep failures local to actual failing/missing turns; preserve separate dialog errors.
- [x] Enforce recommendation-only singleton generation before loader entry, preserving the
      default E2ERunner behavior for other callers; add unsupported-operation regression.
- [x] Run `bash scripts/test/eval-postgres.sh`: strict90 passed / 0 skipped; runtime/tests
      are ready for the implementation commit.

## Task 3: Verification, evidence and draft PR

Files: `evals/datasets/README.md`, `handoff.md`, `changelog.md`, scoped report docs.

- [x] Run `ONMARU_GEMINI_LIVE_SMOKE=0 uv run pytest -q`, `uv run ruff check src tests
      scripts packages`, `uv run mypy`, `bash scripts/test/run-ai-evals.test.sh` and the
      existing `onmaru-eval run --suite pr --baseline evals/onmaru-eval-baseline-report.json`.
- [x] Record actual attempted/grounded/missing/failure counts, source/cassette hashes and
      result digest; state separately that the regression passed and corpus evaluation failed.
- [x] Review final diff against the approved spec and scan local logs/Issue/PR state.
- [x] Commit, push only feature/152-whole-corpus-eval, create draft PR with `Refs #152`:
      https://github.com/YRootLab/onmaru-ai-engine/pull/172 (implementation2664765).
- [ ] Update #152 with measured evidence, exact head/checks and unchanged residual AC;
      report once to the coordinator with worker_done, without merge or issue close.

Legacy Journey scoring artifacts and protected reviewed/sealed RAG datasets have
different contracts and are not converted to executable A2 cases. No result here
claims their coverage, whole production corpus coverage, E5 quality or live Gemini
nightly completion. Existing production/query policy, thresholds, nightly preflight
and BE contracts remain unchanged.
