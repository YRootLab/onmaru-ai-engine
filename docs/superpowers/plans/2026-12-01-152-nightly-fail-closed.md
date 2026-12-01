# #152 Nightly Fail-Closed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make the unfinished nightly evaluation workflow fail explicitly on missing credentials or unconfigured runtime without publishing misleading evaluation results.

**Architecture:** A tiny dependency-free preflight emits only a typed status enum and exits nonzero. The workflow keeps its schedule and Gemini 2.5 Flash secret name, removes the unused fixed-port database and fake `run --runners all` path, and always uploads only the safe diagnostic JSON.

**Global Constraints:** No secret value, new credential, external live call, full-corpus execution, recording refresh, or new metric. Existing strict loopback database harness remains the verification path. #152 stays OPEN.

## Acceptance mapping

- Missing or whitespace `ONMARU_SECRET_GEMINI_API_KEY_CURRENT` => `MISSING_REQUIRED_SECRET`, exit 2.
- Non-empty fake/test secret => `RUNTIME_NOT_CONFIGURED`, exit 3; no runtime or evaluation is claimed.
- Workflow has no `|| true`, old evaluation report upload, fixed port, or sleep-based readiness.
- Diagnostic JSON schema is `nightly-diagnostic.v1` and contains only status; it is uploaded on failures and never presented as a success report.
- Tests cover fake values, network-free execution, stale report absence, failure propagation, and secret-free output.

## Files

- Modify `.github/workflows/eval-nightly.yml`.
- Create `scripts/nightly_preflight.py`.
- Test `tests/evals/test_nightly_preflight.py`.
- Document the intentional nightly failure and remaining runtime/recording/corpus AC in `handoff.md`.

The dynamic loopback strict harness and fixed-port removal from this workflow are separate concerns; strict verification remains in `scripts/test/eval-postgres.sh` and is not changed here.
