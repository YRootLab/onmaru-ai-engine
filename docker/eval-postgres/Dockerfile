FROM paradedb/paradedb:0.27.0-pg17@sha256:8fb8cafe24cd8eb59a9a3daea5a14d7e4d92219734c829351d094368cc693319

# Set default credentials for evaluation container
ENV POSTGRES_DB=onmaru_ai_eval
ENV POSTGRES_USER=onmaru
ENV POSTGRES_PASSWORD=onmaru_eval_secret
ENV PDB_TUNE=false

# Copy schema and initial public corpus snapshot
COPY migrations/ai/001_corpus.sql /docker-entrypoint-initdb.d/20-corpus.sql
COPY migrations/ai/002_rag_activation.sql /docker-entrypoint-initdb.d/21-activation.sql
COPY migrations/ai/003_reviewed_facts.sql /docker-entrypoint-initdb.d/22-facts.sql
COPY migrations/ai/004_pg_search_bm25.sql /docker-entrypoint-initdb.d/23-bm25.sql
COPY migrations/ai/005_source_revocation_bootstrap.sql /docker-entrypoint-initdb.d/24-revocations.sql

EXPOSE 5432
