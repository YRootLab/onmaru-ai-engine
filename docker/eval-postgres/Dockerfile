FROM postgres:16-alpine

# Set default credentials for evaluation container
ENV POSTGRES_DB=onmaru_ai_eval
ENV POSTGRES_USER=onmaru
ENV POSTGRES_PASSWORD=onmaru_eval_secret

# Copy schema and initial public corpus snapshot
COPY init.sql /docker-entrypoint-initdb.d/01-init.sql

EXPOSE 5432
