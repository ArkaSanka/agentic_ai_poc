import os
import uuid

import httpx
import pytest

from ai_engine.nodes.banking import BankingServiceError, execute_transfer, get_account

BASE_URL = "http://localhost:8000"


def _unique_email(label: str) -> str:
    return f"banking-node-{label}-{uuid.uuid4().hex[:8]}@example.com"


def _create_user(email: str, initial_deposit: int) -> dict:
    api_key = os.environ.get("BACKEND_API_KEY", "")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    resp = httpx.post(
        f"{BASE_URL}/users",
        json={"full_name": "AI Engine Test", "email": email, "initial_deposit": initial_deposit},
        headers=headers,
        timeout=10.0,
    )
    resp.raise_for_status()
    return resp.json()


def test_get_account_returns_balance():
    user = _create_user(_unique_email("1"), 5_000)
    account_id = user["account"]["id"]

    result = get_account(account_id, base_url=BASE_URL)

    assert result["account"]["id"] == account_id
    assert result["account"]["balance"] == 5_000


def test_execute_transfer_moves_funds():
    a = _create_user(_unique_email("2"), 10_000)
    b = _create_user(_unique_email("3"), 0)

    result = execute_transfer(
        a["account"]["id"], b["account"]["id"], 1_500, base_url=BASE_URL
    )

    assert result["amount"] == 1_500

    a_after = get_account(a["account"]["id"], base_url=BASE_URL)
    b_after = get_account(b["account"]["id"], base_url=BASE_URL)
    assert a_after["account"]["balance"] == 8_500
    assert b_after["account"]["balance"] == 1_500


def test_execute_transfer_insufficient_funds_raises():
    a = _create_user(_unique_email("4"), 100)
    b = _create_user(_unique_email("5"), 0)

    with pytest.raises(BankingServiceError):
        execute_transfer(a["account"]["id"], b["account"]["id"], 999_999, base_url=BASE_URL)


def test_get_account_not_found_raises():
    with pytest.raises(BankingServiceError):
        get_account(99999999, base_url=BASE_URL)
