import hashlib
import hmac
import os
import time

from slack_sdk import WebClient
from starlette.requests import Request
from starlette.responses import JSONResponse

from cache.redis_client import build_redis_client, load_conversation_history, save_conversation_history
from mcp_server.slack.outbound import send_transfer_alert

SLACK_SIGNING_SECRET = os.environ.get("SLACK_SIGNING_SECRET", "")
SLACK_BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")

_MAX_TIMESTAMP_SKEW_SECONDS = 60 * 5

# Posted as a placeholder immediately, then edited in place via chat.update as
# the graph makes progress and finally with the real answer — so a Slack
# thread reads as a live conversation, not a single delayed reply.
WORKING_MESSAGE = ":hourglass_flowing_sand: Working on it…"
INTENT_PROGRESS_MESSAGES = {
    "rag_documents": ":books: Checking our policy documents…",
    "text_to_sql": ":bar_chart: Running the numbers…",
    "simplebank_service": ":money_with_wings: Processing your request…",
    "web_search": ":globe_with_meridians: Searching the web…",
}


def verify_slack_signature(
    body: bytes, timestamp: str, signature: str, *, signing_secret: str | None = None
) -> bool:
    signing_secret = signing_secret if signing_secret is not None else SLACK_SIGNING_SECRET
    if not signing_secret or not timestamp or not signature:
        return False
    try:
        if abs(time.time() - int(timestamp)) > _MAX_TIMESTAMP_SKEW_SECONDS:
            return False
    except ValueError:
        return False

    basestring = f"v0:{timestamp}:{body.decode()}"
    computed = "v0=" + hmac.new(
        signing_secret.encode(), basestring.encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(computed, signature)


def register_slack_routes(
    mcp, graph, slack_client: WebClient | None = None, redis_client=None
):
    """Registers POST /slack/events on the given FastMCP instance. Returns the
    handler function directly too, so tests can invoke it without a live server."""
    client = slack_client or (WebClient(token=SLACK_BOT_TOKEN) if SLACK_BOT_TOKEN else None)
    redis_client = redis_client or build_redis_client()
    seen_event_ids: set[str] = set()

    def _handle_message(event: dict) -> None:
        channel = event["channel"]
        # thread_ts is present on replies within an existing thread; a
        # top-level channel message only has ts. Either way this anchors both
        # the Slack reply thread and the Redis conversation-history key, so a
        # multi-turn Slack thread maps onto one continuous memory.
        thread_anchor = event.get("thread_ts") or event.get("ts")
        thread_key = f"{channel}:{thread_anchor}"
        message = event.get("text", "")

        history = load_conversation_history(redis_client, thread_key)

        message_ts = None
        if client:
            posted = client.chat_postMessage(
                channel=channel, thread_ts=thread_anchor, text=WORKING_MESSAGE
            )
            message_ts = posted["ts"]

        final_state: dict = {}
        for update in graph.stream(
            {"message": message, "thread_id": thread_key, "history": history},
            stream_mode="updates",
        ):
            for node_name, node_output in update.items():
                final_state.update(node_output)
                if node_name == "router" and client and message_ts:
                    progress_text = INTENT_PROGRESS_MESSAGES.get(
                        node_output.get("intent"), WORKING_MESSAGE
                    )
                    client.chat_update(channel=channel, ts=message_ts, text=progress_text)

        if final_state.get("history"):
            save_conversation_history(redis_client, thread_key, final_state["history"])

        if final_state.get("intent") == "simplebank_service" and final_state.get(
            "transfer_result"
        ):
            send_transfer_alert(final_state["transfer_result"])

        if client and message_ts:
            client.chat_update(
                channel=channel, ts=message_ts, text=final_state.get("response", "")
            )

    @mcp.custom_route("/slack/events", methods=["POST"])
    async def slack_events(request: Request) -> JSONResponse:
        body = await request.body()
        timestamp = request.headers.get("X-Slack-Request-Timestamp", "")
        signature = request.headers.get("X-Slack-Signature", "")

        if not verify_slack_signature(body, timestamp, signature):
            return JSONResponse({"error": "invalid signature"}, status_code=401)

        payload = await request.json()

        if payload.get("type") == "url_verification":
            return JSONResponse({"challenge": payload["challenge"]})

        event_id = payload.get("event_id")
        if event_id and event_id in seen_event_ids:
            return JSONResponse({"ok": True})  # Slack retried an already-handled event
        if event_id:
            seen_event_ids.add(event_id)

        event = payload.get("event", {})
        if event.get("type") == "message" and not event.get("bot_id"):
            _handle_message(event)

        return JSONResponse({"ok": True})

    return slack_events
