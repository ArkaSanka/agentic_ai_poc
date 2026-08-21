import hashlib
import hmac
import time

from mcp_server.slack.inbound import verify_slack_signature

SECRET = "test-signing-secret"


def _sign(body: str, timestamp: str, secret: str = SECRET) -> str:
    basestring = f"v0:{timestamp}:{body}"
    return "v0=" + hmac.new(secret.encode(), basestring.encode(), hashlib.sha256).hexdigest()


def test_valid_signature_passes():
    body = b'{"type":"event_callback"}'
    timestamp = str(int(time.time()))
    signature = _sign(body.decode(), timestamp)

    assert verify_slack_signature(body, timestamp, signature, signing_secret=SECRET) is True


def test_wrong_secret_fails():
    body = b'{"type":"event_callback"}'
    timestamp = str(int(time.time()))
    signature = _sign(body.decode(), timestamp, secret="wrong-secret")

    assert verify_slack_signature(body, timestamp, signature, signing_secret=SECRET) is False


def test_tampered_body_fails():
    body = b'{"type":"event_callback"}'
    timestamp = str(int(time.time()))
    signature = _sign(body.decode(), timestamp)

    tampered_body = b'{"type":"tampered"}'
    assert verify_slack_signature(tampered_body, timestamp, signature, signing_secret=SECRET) is False


def test_stale_timestamp_fails_replay_protection():
    body = b'{"type":"event_callback"}'
    old_timestamp = str(int(time.time()) - 60 * 10)  # 10 minutes old
    signature = _sign(body.decode(), old_timestamp)

    assert verify_slack_signature(body, old_timestamp, signature, signing_secret=SECRET) is False


def test_missing_signing_secret_fails_closed():
    body = b'{"type":"event_callback"}'
    timestamp = str(int(time.time()))
    signature = _sign(body.decode(), timestamp)

    assert verify_slack_signature(body, timestamp, signature, signing_secret="") is False
