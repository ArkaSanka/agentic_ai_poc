import os
import re
from collections.abc import Sequence

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

OTEL_EXPORTER_OTLP_ENDPOINT = os.environ.get(
    "OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317"
)

REDACTED_VALUE = "[REDACTED]"
# Matches any span attribute key that plausibly carries financial/PII data,
# regardless of which service or node set it — a substring match rather than
# a fixed allowlist, so a newly added "bank.foo.balance" attribute is covered
# without needing to update this list too.
_SENSITIVE_KEY_PATTERN = re.compile(r"account_id|balance|amount_cents|\bssn\b", re.IGNORECASE)


class RedactingSpanExporter(SpanExporter):
    """Wraps another exporter, scrubbing sensitive attribute values before
    they leave the process — closes the gap where tracing would otherwise
    put account numbers/balances in plaintext into Jaeger."""

    def __init__(self, wrapped: SpanExporter):
        self._wrapped = wrapped

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        for span in spans:
            # BoundedAttributes (the concrete type behind ReadableSpan's
            # read-only .attributes view) locks itself via an `_immutable`
            # flag once the span ends — __setitem__ raises TypeError while
            # it's set. Flipping it off for the duration of the redaction is
            # the only way to mutate an already-ended span's attributes.
            attributes = getattr(span, "_attributes", None)
            if not attributes:
                continue
            was_immutable = getattr(attributes, "_immutable", False)
            attributes._immutable = False
            try:
                for key in list(attributes.keys()):
                    if _SENSITIVE_KEY_PATTERN.search(key):
                        attributes[key] = REDACTED_VALUE
            finally:
                attributes._immutable = was_immutable
        return self._wrapped.export(spans)

    def shutdown(self) -> None:
        self._wrapped.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._wrapped.force_flush(timeout_millis)


def setup_tracing(service_name: str, *, batch: bool = True) -> trace.Tracer:
    """Configures a TracerProvider exporting to Jaeger via OTLP and installs
    it as the global provider. Call once per process at startup."""
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": os.environ.get("SERVICE_VERSION", "0.1.0"),
            "deployment.environment": os.environ.get("DEPLOYMENT_ENVIRONMENT", "development"),
        }
    )
    provider = TracerProvider(resource=resource)
    otlp_exporter = OTLPSpanExporter(endpoint=OTEL_EXPORTER_OTLP_ENDPOINT, insecure=True)
    exporter = RedactingSpanExporter(otlp_exporter)
    processor_cls = BatchSpanProcessor if batch else SimpleSpanProcessor
    provider.add_span_processor(processor_cls(exporter))
    trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)


def instrument_fastapi(app) -> None:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    FastAPIInstrumentor.instrument_app(app)


def instrument_httpx() -> None:
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    HTTPXClientInstrumentor().instrument()


def instrument_sqlalchemy(engine) -> None:
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    SQLAlchemyInstrumentor().instrument(engine=engine)


def instrument_redis() -> None:
    from opentelemetry.instrumentation.redis import RedisInstrumentor

    RedisInstrumentor().instrument()
