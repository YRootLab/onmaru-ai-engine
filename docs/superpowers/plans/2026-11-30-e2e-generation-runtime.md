# #152 actual E2E generation boundary

Base: develop 6c1c62c. No open overlapping PR or assignee at start.

1. Inject a trusted generation-input loader into E2ERunner. The loader receives
   the actual validated approval; its returned approval must equal that plan.
   EvidenceGenerator then validates evidence allowlists, versions, source spans,
   facts and provider output. This is a generation boundary, not completed DB E2E.
2. Instantiate the real GeminiAdapter/EvidenceGenerator with cassette transport.
   Offline evaluation uses the existing gemini-2.5-flash model and a synthetic
   API key; this runner is not a live credential provisioning path.
3. Remove unconditional grounded=True. Missing loader/cassette, mismatched
   approval/evidence and provider failures yield ERROR/grounded=False. The CLI
   returns nonzero for failed E2E cases even when plan gates pass or --no-gate
   is used. Default PR CI runs qu/plan; explicit --runners all without runtime
   wiring intentionally fails and is covered by a separate CLI regression.
4. Verify actual generated proposal success using public source/fact fixtures
   through the loader and production validators, record and replay it, then test
   dependency/error paths and zero live dispatch during offline playback.
5. Run full checks, review, partial PR and mandatory CI; report before merge.

Unresolved: production PostgreSQL snapshots/search and multi-turn runner wiring,
CLI configuration of those loaders and live nightly recording evidence. Current
docker seed schema differs from production corpus/chunks schema. No threshold
change. A2 slot-accuracy versus rejection semantics are tracked separately in
https://github.com/YRootLab/onmaru-ai-engine/issues/156.
