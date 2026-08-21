FROM python:3.12-slim
WORKDIR /app/backend

RUN groupadd -r appuser && useradd -r -g appuser appuser

COPY backend/pyproject.toml ./
RUN pip install --no-cache-dir \
    "fastapi>=0.115" "uvicorn[standard]>=0.30" "sqlmodel>=0.0.22" \
    "psycopg[binary]>=3.2" "alembic>=1.13" "pydantic[email]>=2.9" \
    "opentelemetry-api>=1.27" "opentelemetry-sdk>=1.27" \
    "opentelemetry-exporter-otlp-proto-grpc>=1.27" \
    "opentelemetry-instrumentation-fastapi>=0.48b0" \
    "opentelemetry-instrumentation-sqlalchemy>=0.48b0" \
    "opentelemetry-instrumentation-redis>=0.48b0" \
    "redis>=5.0" "argon2-cffi>=23.1"

COPY backend/ ./
COPY libs/ /app/libs/
RUN chown -R appuser:appuser /app

ENV PYTHONPATH=/app/libs
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
