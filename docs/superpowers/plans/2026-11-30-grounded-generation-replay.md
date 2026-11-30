# #152 production generation replay integration

Base: develop 3393f59. Partial #152; no query/policy modifications.

1. Add evaluation-only GeminiTransport wrapper using existing LLMRecorder. Cache the actual request body (prompt and response schema), model and explicit prompt/schema versions. Never persist request headers or input text. Only public synthetic fixtures may be recorded.
2. Run real GeminiAdapter and EvidenceGenerator in integration tests with an injected transport. Verify valid claims, invalid output, unsupported claims, evidence rejection, missing playback and zero live dispatch during replay. Keep production adapter timeout and validation in place.
3. Verify focused/full pytest, Ruff, mypy and shell eval checks. Reconcile logs/open PRs, request coordinator review, open partial develop PR and inspect mandatory CI.

Remaining AC: PostgreSQL retrieval, runtime runner/dialog integration, real nightly recording and metric-change evidence. No credential is available; no live AC is claimed.

Read-only governance finding: AGENTS requires protected shared branches, but develop protection API returned HTTP404 and CI push trigger remains master. This PR changes neither setting; follow-up belongs to repository governance.
