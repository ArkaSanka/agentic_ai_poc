import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from temporalio import activity
from temporalio.client import Client
from temporalio.worker import Worker

from temporal_worker.workflows import BankIntelligenceWorkflow

TEMPORAL_ADDRESS = "localhost:7233"


@activity.defn(name="run_bank_assistant_graph")
def fake_run_bank_assistant_graph(
    message: str, thread_id: str, run_id: str, session_token: str | None = None
) -> dict:
    """Stand-in registered under the same activity name — proves the
    Workflow->Activity wiring works without needing the real LangGraph deps."""
    return {
        "intent": "rag_documents",
        "response": f"(fake) answered: {message}",
        "thread_id": thread_id,
        "run_id": run_id,
        "session_token": session_token,
    }


@pytest.mark.asyncio
async def test_workflow_processes_signaled_turn_and_exposes_result_via_query():
    client = await Client.connect(TEMPORAL_ADDRESS)
    task_queue = f"test-queue-{uuid.uuid4().hex[:8]}"

    with ThreadPoolExecutor(max_workers=5) as executor:
        worker = Worker(
            client,
            task_queue=task_queue,
            workflows=[BankIntelligenceWorkflow],
            activities=[fake_run_bank_assistant_graph],
            activity_executor=executor,
        )
        async with worker:
            handle = await client.start_workflow(
                BankIntelligenceWorkflow.run,
                args=["thread-1"],
                id=f"test-workflow-{uuid.uuid4().hex[:8]}",
                task_queue=task_queue,
            )
            await handle.signal(
                BankIntelligenceWorkflow.submit_message,
                args=["what is our loan threshold?", "run-1", "fake-session-token"],
            )

            result = None
            for _ in range(50):
                result = await handle.query(BankIntelligenceWorkflow.get_result, args=["run-1"])
                if result is not None:
                    break
                await asyncio.sleep(0.2)

            await handle.terminate(reason="test cleanup")

    assert result is not None
    assert result["intent"] == "rag_documents"
    assert "loan threshold" in result["response"]
    assert result["thread_id"] == "thread-1"
    assert result["run_id"] == "run-1"
    assert result["session_token"] == "fake-session-token"
