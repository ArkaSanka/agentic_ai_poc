from temporalio import activity

from ai_engine.graph import build_graph
from cache.redis_client import build_redis_client, publish_progress

_graph = None


def _get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


@activity.defn
def run_bank_assistant_graph(
    message: str, thread_id: str, run_id: str, session_token: str | None = None
) -> dict:
    graph = _get_graph()
    redis_client = build_redis_client()

    final_state: dict = {}
    for update in graph.stream(
        {"message": message, "thread_id": thread_id, "session_token": session_token},
        stream_mode="updates",
    ):
        for node_name, node_output in update.items():
            publish_progress(
                redis_client,
                run_id,
                {"node": node_name, **{k: str(v) for k, v in node_output.items()}},
            )
            final_state.update(node_output)

    publish_progress(redis_client, run_id, {"node": "__complete__"})
    return final_state
