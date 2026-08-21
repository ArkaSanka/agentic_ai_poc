import uuid

import pytest
from fastapi.testclient import TestClient

DEFAULT_PASSWORD = "correct-horse-battery-staple"


def _unique_email(label: str) -> str:
    return f"{label}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.fixture()
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def _signup(client, label, initial_deposit=0):
    email = _unique_email(label)
    resp = client.post(
        "/users",
        json={
            "full_name": label,
            "email": email,
            "password": DEFAULT_PASSWORD,
            "initial_deposit": initial_deposit,
        },
    )
    assert resp.status_code == 200, resp.text
    return email, resp.json()["account"]["id"]


def _signup_and_login(client, label, initial_deposit=0):
    email, account_id = _signup(client, label, initial_deposit=initial_deposit)
    login = client.post("/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    assert login.status_code == 200, login.text
    return login.json()["token"], account_id


def test_signup_succeeds_without_any_api_key(client):
    resp = client.post(
        "/users",
        json={
            "full_name": "New User",
            "email": _unique_email("public-signup"),
            "password": DEFAULT_PASSWORD,
        },
    )
    assert resp.status_code == 200
    assert "password" not in resp.json()["user"]
    assert "password_hash" not in resp.json()["user"]


def test_signup_duplicate_email_rejected(client):
    email = _unique_email("dup")
    payload = {"full_name": "Dup", "email": email, "password": DEFAULT_PASSWORD}
    assert client.post("/users", json=payload).status_code == 200
    assert client.post("/users", json=payload).status_code == 409


def test_login_succeeds_with_correct_password(client):
    email, _ = _signup(client, "login-ok")
    resp = client.post("/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    assert resp.status_code == 200
    assert resp.json()["token"]
    assert resp.json()["user"]["email"] == email


def test_login_rejects_wrong_password(client):
    email, _ = _signup(client, "login-bad")
    resp = client.post("/auth/login", json={"email": email, "password": "wrong-password"})
    assert resp.status_code == 401


def test_login_rejects_unknown_email(client):
    resp = client.post(
        "/auth/login", json={"email": _unique_email("nobody"), "password": "whatever123"}
    )
    assert resp.status_code == 401


def test_users_me_requires_valid_session(client):
    assert client.get("/users/me").status_code == 401


def test_users_me_returns_profile_for_valid_session(client):
    token, _ = _signup_and_login(client, "me")
    resp = client.get("/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["email"].startswith("me-")


def test_get_account_forbidden_for_non_owner(client):
    _token_a, account_a = _signup_and_login(client, "owner-a")
    token_b, _account_b = _signup_and_login(client, "owner-b")

    resp = client.get(f"/accounts/{account_a}", headers={"Authorization": f"Bearer {token_b}"})
    assert resp.status_code == 403


def test_get_account_allowed_for_owner(client):
    token, account_id = _signup_and_login(client, "owner-self")

    resp = client.get(f"/accounts/{account_id}", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["account"]["id"] == account_id


def test_get_account_still_works_for_service_caller_with_no_session():
    """The LangGraph banking node (Slack path) has no per-user login concept
    and authenticates with the shared service key instead — must keep
    working unrestricted when BACKEND_API_KEY isn't configured (dev mode,
    matching require_api_key's existing bypass)."""
    from app.main import app

    with TestClient(app) as client:
        _token, account_id = _signup_and_login(client, "service-caller")
        resp = client.get(f"/accounts/{account_id}")  # no Authorization header at all
        assert resp.status_code == 200


def test_transfer_forbidden_when_from_account_not_owned(client):
    token_a, account_a = _signup_and_login(client, "xfer-a", initial_deposit=5000)
    _token_b, account_b = _signup_and_login(client, "xfer-b", initial_deposit=5000)

    resp = client.post(
        "/transfers",
        json={"from_account_id": account_b, "to_account_id": account_a, "amount": 100},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp.status_code == 403


def test_transfer_allowed_when_from_account_owned(client):
    token_a, account_a = _signup_and_login(client, "xfer-owned-a", initial_deposit=5000)
    _token_b, account_b = _signup_and_login(client, "xfer-owned-b", initial_deposit=0)

    resp = client.post(
        "/transfers",
        json={"from_account_id": account_a, "to_account_id": account_b, "amount": 100},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp.status_code == 200


def test_logout_invalidates_session(client):
    token, _ = _signup_and_login(client, "logout")
    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    logout = client.post("/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logout.status_code == 200

    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
