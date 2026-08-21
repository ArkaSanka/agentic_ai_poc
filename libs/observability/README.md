# libs/observability

Shared OpenTelemetry bootstrap, used by every Python service (`backend`, `mcp_server`, `temporal_worker`) — one `setup_tracing()` call per process, plus opt-in per-framework instrumentation helpers.

## What it does

- **`setup_tracing(service_name)`** configures a `TracerProvider` with an OTLP exporter pointed at Jaeger, tagged with `service.name`/`service.version`/`deployment.environment` resource attributes, and installs it as the global provider.
- **`instrument_fastapi` / `instrument_httpx` / `instrument_sqlalchemy` / `instrument_redis`** — thin wrappers around the corresponding `opentelemetry-instrumentation-*` packages, called individually per service depending on what that service actually uses (e.g. `backend` instruments FastAPI + SQLAlchemy + Redis; `temporal_worker` instruments httpx + Redis).
- All of this is gated behind `if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")` at each call site — tracing is entirely opt-in per deployment, not a hard dependency.

## Resiliency / safety

- **`RedactingSpanExporter`** wraps the real OTLP exporter and scrubs any span attribute whose key matches a sensitive-data pattern (`account_id`, `balance`, `amount_cents`, `ssn` — case-insensitive, substring match) before spans leave the process. This closes the gap where distributed tracing would otherwise put real account numbers and balances in plaintext into Jaeger. It's a substring match rather than a fixed allowlist specifically so a newly added `bank.foo.balance`-shaped attribute anywhere in the codebase is covered automatically, without needing to update this list.
- Uses `BatchSpanProcessor` by default (lower overhead, async export) with a `SimpleSpanProcessor` option available for tests/debugging where synchronous export matters.
