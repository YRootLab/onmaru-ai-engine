#!/usr/bin/env bash
# Disposable local-only database: never consumes an external DSN.
set -euo pipefail
container="onmaru-eval-${RANDOM}-$$"
trap 'docker rm -fv "$container" >/dev/null 2>&1 || true' EXIT
docker build -f docker/eval-postgres/Dockerfile -t onmaru-eval-postgres:ci .
docker run -d --name "$container" --memory=1g -p 127.0.0.1::5432 \
  onmaru-eval-postgres:ci >/dev/null
ready=false
for attempt in {1..30}; do
  if docker exec "$container" pg_isready -h 127.0.0.1 -U onmaru -d onmaru_ai_eval -q; then
    ready=true
    break
  fi
  sleep 1
done
if [ "$ready" != true ]; then
  docker logs "$container"
  exit 1
fi
binding=$(docker port "$container" 5432/tcp)
export ONMARU_TEST_POSTGRES_DSN="postgresql://onmaru:onmaru_eval_secret@127.0.0.1:${binding##*:}/onmaru_ai_eval"
export ONMARU_REQUIRE_PG_SEARCH=1
uv run python -c '
import os
import psycopg
with psycopg.connect(os.environ["ONMARU_TEST_POSTGRES_DSN"]) as db:
    assert db.info.server_version // 10000 == 17
    versions = dict(db.execute("SELECT extname, extversion FROM pg_extension"))
    assert versions["pg_search"] == "0.27.0", versions
    assert versions["vector"] == "0.8.6", versions
    for table in ("corpus_revisions", "documents", "chunks", "embeddings", "reviewed_facts",
                  "rag_activation_decisions", "revocation_snapshot_staging_state"):
        assert db.execute("SELECT to_regclass(%s)", ("ai." + table,)).fetchone()[0] is not None
    assert db.execute("SELECT to_regclass(%s)", ("ai.chunks_search_bm25_idx",)).fetchone()[0]
print("Production migrations and pinned PG17/pg_search0.27.0/vector0.8.6 verified")
'
uv run pytest tests/storage/test_pg_search_route_integration.py -q "$@"
