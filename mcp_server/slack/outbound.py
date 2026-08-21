import os
from datetime import UTC, datetime

import httpx

SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")


def build_transfer_alert_blocks(transfer_result: dict) -> list[dict]:
    return [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    ":white_check_mark: *Transfer completed*\n"
                    f"*Amount:* ${transfer_result['amount'] / 100:.2f}\n"
                    f"*From account:* {transfer_result['from_account_id']}\n"
                    f"*To account:* {transfer_result['to_account_id']}\n"
                    f"*Time:* {datetime.now(UTC).isoformat()}"
                ),
            },
        }
    ]


def send_transfer_alert(
    transfer_result: dict,
    *,
    webhook_url: str | None = None,
    client: httpx.Client | None = None,
) -> bool:
    """Returns False (no-op) when no webhook is configured, e.g. local dev
    without Slack — this is intentionally silent rather than an error."""
    webhook_url = webhook_url if webhook_url is not None else SLACK_WEBHOOK_URL
    if not webhook_url:
        return False

    blocks = build_transfer_alert_blocks(transfer_result)
    owns_client = client is None
    client = client or httpx.Client(timeout=10.0)
    try:
        resp = client.post(webhook_url, json={"blocks": blocks})
        resp.raise_for_status()
    finally:
        if owns_client:
            client.close()
    return True
