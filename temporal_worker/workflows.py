import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from temporal_worker.activities import run_bank_assistant_graph

# A session with no new turns for this long is considered over — the
# workflow exits, and copilotkit_runtime's signalWithStart transparently
# begins a fresh execution on the next message.
SESSION_IDLE_TIMEOUT = timedelta(minutes=30)
# Bounds workflow history size for long sessions — each turn adds
# activity-start/complete events, so continue-as-new well before Temporal's
# history limits keeps replay cheap. Conversation history itself lives in
# Redis (cache.redis_client), not workflow memory, so nothing needs to be
# carried forward across the restart.
MAX_TURNS_BEFORE_CONTINUE = 200


@workflow.defn
class BankIntelligenceWorkflow:
    """One execution per chat *session* (thread_id), not per turn. Each user
    message arrives as a signal — copilotkit_runtime's signalWithStart starts
    this workflow on the first turn and signals the same running execution on
    every turn after, so a single Temporal-visible history spans the whole
    conversation instead of resetting each turn. A failed turn is caught and
    recorded rather than taking down the session, so one bad message doesn't
    force the customer to restart the whole conversation."""

    def __init__(self) -> None:
        self._pending: list[tuple[str, str, str | None]] = []
        self._results: dict[str, dict] = {}
        self._turns_processed = 0

    @workflow.signal
    def submit_message(self, message: str, run_id: str, session_token: str | None = None) -> None:
        self._pending.append((message, run_id, session_token))

    @workflow.query
    def get_result(self, run_id: str) -> dict | None:
        return self._results.get(run_id)

    @workflow.run
    async def run(self, thread_id: str) -> None:
        while True:
            try:
                await workflow.wait_condition(
                    lambda: bool(self._pending), timeout=SESSION_IDLE_TIMEOUT
                )
            except asyncio.TimeoutError:
                return

            message, run_id, session_token = self._pending.pop(0)
            try:
                result = await workflow.execute_activity(
                    run_bank_assistant_graph,
                    args=[message, thread_id, run_id, session_token],
                    start_to_close_timeout=timedelta(seconds=60),
                    retry_policy=RetryPolicy(maximum_attempts=3),
                )
            except ActivityError as exc:
                result = {
                    "error": str(exc),
                    "response": "Sorry, something went wrong processing that message.",
                }
            self._results[run_id] = result
            self._turns_processed += 1

            if self._turns_processed >= MAX_TURNS_BEFORE_CONTINUE:
                workflow.continue_as_new(thread_id)
