from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExportResult

from observability.otel_setup import REDACTED_VALUE, RedactingSpanExporter


class _CapturingExporter:
    def __init__(self):
        self.exported_spans = []

    def export(self, spans):
        self.exported_spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self):
        pass

    def force_flush(self, timeout_millis=30000):
        return True


def _emit_span(attributes: dict):
    capturing = _CapturingExporter()
    redacting = RedactingSpanExporter(capturing)
    provider = TracerProvider(resource=Resource.create({"service.name": "test"}))
    provider.add_span_processor(SimpleSpanProcessor(redacting))
    tracer = provider.get_tracer("test")

    with tracer.start_as_current_span("test-span") as span:
        for key, value in attributes.items():
            span.set_attribute(key, value)

    provider.shutdown()
    return capturing.exported_spans[0]


def test_account_id_attributes_are_redacted():
    span = _emit_span({"bank.transfer.from_account_id": 4242, "bank.transfer.to_account_id": 1337})

    assert span.attributes["bank.transfer.from_account_id"] == REDACTED_VALUE
    assert span.attributes["bank.transfer.to_account_id"] == REDACTED_VALUE


def test_balance_attributes_are_redacted():
    span = _emit_span({"bank.account.balance": 123456})

    assert span.attributes["bank.account.balance"] == REDACTED_VALUE


def test_non_sensitive_attributes_pass_through_unchanged():
    span = _emit_span({"bank.intent": "rag_documents", "bank.rag.source_count": 2})

    assert span.attributes["bank.intent"] == "rag_documents"
    assert span.attributes["bank.rag.source_count"] == 2


def test_empty_attributes_do_not_raise():
    span = _emit_span({})
    assert span is not None
