import httpx

from mcp_server.slack.outbound import build_transfer_alert_blocks, send_transfer_alert


def test_build_transfer_alert_blocks_formats_amount_and_accounts():
    blocks = build_transfer_alert_blocks(
        {"amount": 2500, "from_account_id": 10, "to_account_id": 11}
    )
    text = blocks[0]["text"]["text"]
    assert "$25.00" in text
    assert "account:* 10" in text
    assert "account:* 11" in text


def test_send_transfer_alert_posts_to_webhook():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = request.read()
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    sent = send_transfer_alert(
        {"amount": 2500, "from_account_id": 10, "to_account_id": 11},
        webhook_url="https://hooks.slack.test/services/T000/B000/XXXX",
        client=client,
    )

    assert sent is True
    assert captured["url"] == "https://hooks.slack.test/services/T000/B000/XXXX"
    assert b"Transfer completed" in captured["body"]


def test_send_transfer_alert_noop_when_no_webhook_configured():
    sent = send_transfer_alert(
        {"amount": 100, "from_account_id": 1, "to_account_id": 2}, webhook_url=""
    )
    assert sent is False


def test_send_transfer_alert_raises_on_webhook_failure():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal error")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    try:
        send_transfer_alert(
            {"amount": 100, "from_account_id": 1, "to_account_id": 2},
            webhook_url="https://hooks.slack.test/services/T000/B000/XXXX",
            client=client,
        )
        raise AssertionError("expected httpx.HTTPStatusError")
    except httpx.HTTPStatusError:
        pass
