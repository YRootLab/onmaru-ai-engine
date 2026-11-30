# Project roadmap

## Direction

- Evolve the FastAPI baseline toward the AI-RAG design in [docs/ai-rag/README.md](docs/ai-rag/README.md).
- Keep the AI engine image publication separate from the backend-owned Lightsail deployment, as described in [README.md](README.md).

## Milestones

- Establish independent validation and image publication for the AI engine.
- Deliver corpus indexing, retrieval, and evidence-based generation in stages.
- Validate coexistence with the backend before operating the AI engine in production.

## P1 Priority Order (Evidence Drop-off Decisions - Issue #125)

Based on the evidence-stage drop-off measurement ([evidence-stage-dropoff-report.md](evals/reports/evidence-stage-dropoff-report.md)), 95.4% of candidate drop-offs occur at the evidence selection stage due to missing `APPROVED` facts in `ai.reviewed_facts`. P1 execution priority is strictly ordered as:

1. **P1-1 (Issue #128)**: Grounding Tier A (Catalog Facts) and Claim Allowance Policy. Immediately unblocks candidates using verified catalog metadata (name, category, address, region, status).
2. **P1-2 (Issue #130)**: Raw Description Ingestion, Text Chunking, and Grounding Tier B (Raw Document Spans).
3. **P1-3 (Issue #131)**: Offline Review Pipeline for Subjective Vibes, Companions, and Grounding Tier C (Editorial Reviewed Facts).

Track scoped implementation work in GitHub Issues after triage.
