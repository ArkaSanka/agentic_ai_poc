import asyncio
import os
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.contrib.opentelemetry import TracingInterceptor
from temporalio.worker import Worker

from temporal_worker.activities import run_bank_assistant_graph
from temporal_worker.workflows import BankIntelligenceWorkflow

TEMPORAL_ADDRESS = os.environ.get("TEMPORAL_ADDRESS", "localhost:7233")
TASK_QUEUE = "bank-intelligence-task-queue"


async def main() -> None:
    interceptors = []
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from observability.otel_setup import instrument_httpx, instrument_redis, setup_tracing

        setup_tracing("temporal-worker")
        instrument_httpx()
        instrument_redis()
        # Continues the trace context started by the copilotkit_runtime
        # sidecar across the workflow/activity boundary — without this, the
        # trace would break at the Temporal queue hop.
        interceptors = [TracingInterceptor()]

    client = await Client.connect(TEMPORAL_ADDRESS, interceptors=interceptors)
    with ThreadPoolExecutor(max_workers=10) as executor:
        worker = Worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[BankIntelligenceWorkflow],
            activities=[run_bank_assistant_graph],
            activity_executor=executor,
        )
        await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
