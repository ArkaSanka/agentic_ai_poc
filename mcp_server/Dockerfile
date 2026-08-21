# Build context: repo root (needs sibling ai_engine/ and libs/ packages via PYTHONPATH)
FROM python:3.12-slim
WORKDIR /app

RUN groupadd -r appuser && useradd -r -g appuser appuser

RUN pip install --no-cache-dir \
    "fastmcp>=2.3" "slack-sdk>=3.33" "httpx>=0.27" \
    "langgraph>=0.2" "langchain-openai>=0.2" "langchain-core>=0.3" "qdrant-client>=1.11" \
    "pydantic>=2.9" "sqlalchemy>=2.0" "psycopg[binary]>=3.2" "exa-py>=1.7" "redis>=5.0" \
    "opentelemetry-api>=1.27" "opentelemetry-sdk>=1.27" \
    "opentelemetry-exporter-otlp-proto-grpc>=1.27" "opentelemetry-instrumentation-httpx>=0.48b0" \
    "opentelemetry-instrumentation-redis>=0.48b0"

COPY ai_engine/ ai_engine/
COPY libs/ libs/
COPY mcp_server/ mcp_server/
COPY data/ data/
RUN chown -R appuser:appuser /app

ENV PYTHONPATH=/app:/app/libs
USER appuser
EXPOSE 8002
CMD ["python", "mcp_server/server.py"]
