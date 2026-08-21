import os

from fastmcp import FastMCP

from ai_engine.graph import build_graph
from cache.redis_client import build_redis_client, load_conversation_history, save_conversation_history
from mcp_server.slack.inbound import register_slack_routes
from mcp_server.slack.outbound import send_transfer_alert

if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from observability.otel_setup import instrument_httpx, instrument_redis, setup_tracing

    setup_tracing("mcp-server")
    instrument_httpx()
    instrument_redis()

mcp = FastMCP("SimpleBank AI")
_graph = build_graph()
_redis_client = build_redis_client()
register_slack_routes(mcp, _graph)


@mcp.tool()
def query_bank_intelligence(message: str, thread_id: str | None = None) -> dict:
    """Answer a banking question or execute a banking action via the SimpleBank AI assistant.

    Routes to document RAG, Text-to-SQL analytics, a live banking transaction,
    or a web search, depending on intent. `thread_id` scopes multi-turn memory —
    prior turns for the same thread_id are loaded from Redis before routing and
    the updated history is saved back after, so a client can hold a real
    conversation across repeated calls instead of one-shot Q&A.
    """
    thread_id = thread_id or "default"
    history = load_conversation_history(_redis_client, thread_id)
    result = _graph.invoke({"message": message, "thread_id": thread_id, "history": history})
    if result.get("history"):
        save_conversation_history(_redis_client, thread_id, result["history"])
    if result.get("intent") == "simplebank_service" and result.get("transfer_result"):
        send_transfer_alert(result["transfer_result"])
    return {
        "intent": result.get("intent"),
        "response": result.get("response"),
        "sources": result.get("sources", []),
    }


if __name__ == "__main__":
    # host must be 0.0.0.0, not the FastMCP default of 127.0.0.1 — otherwise
    # this is unreachable from outside the container (Docker's published
    # port forwards via the bridge interface, not loopback).
    mcp.run(transport="sse", host="0.0.0.0", port=int(os.environ.get("MCP_PORT", 8002)))
