import asyncio
import os
import sys
from concurrent.futures import ThreadPoolExecutor

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "libs"))

from temporalio import activity
from temporalio.client import Client
from temporalio.worker import Worker

from cache.redis_client import build_redis_client, publish_progress
from temporal_worker.workflows import BankIntelligenceWorkflow

TEMPORAL_ADDRESS = os.environ.get("TEMPORAL_ADDRESS", "localhost:7233")
TASK_QUEUE = os.environ.get("TEMPORAL_TASK_QUEUE", "bank-intelligence-task-queue")


@activity.defn(name="run_bank_assistant_graph")
def fake_run_bank_assistant_graph(
    message: str, thread_id: str, run_id: str, session_token: str | None = None
) -> dict:
    """Stands in for the real Activity, but publishes to Redis Streams the
    same way it does — proves the TS sidecar's XREADGROUP consumption works
    against a genuinely running cross-language Temporal execution."""
    redis_client = build_redis_client()
    publish_progress(redis_client, run_id, {"node": "router", "intent": "rag_documents"})
    response_text = f"(fake worker) answered: {message}"
    publish_progress(redis_client, run_id, {"node": "rag_documents", "response": response_text})
    publish_progress(redis_client, run_id, {"node": "__complete__"})
    return {
        "intent": "rag_documents",
        "response": response_text,
        "thread_id": thread_id,
        "run_id": run_id,
    }


async def main() -> None:
    client = await Client.connect(TEMPORAL_ADDRESS)
    with ThreadPoolExecutor(max_workers=5) as executor:
        worker = Worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[BankIntelligenceWorkflow],
            activities=[fake_run_bank_assistant_graph],
            activity_executor=executor,
        )
        print("FAKE_WORKER_READY", flush=True)
        await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
