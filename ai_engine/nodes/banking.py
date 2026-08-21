import os
from typing import Literal

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from ai_engine.history import history_to_messages

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
BACKEND_API_KEY = os.environ.get("BACKEND_API_KEY", "")

EXTRACT_SYSTEM_PROMPT = (
    "Extract the transfer parameters from the user's request. Convert the amount "
    "to integer cents (e.g. $25 -> 2500). If the source account is not explicitly "
    "stated as an account ID anywhere in the message or prior conversation (e.g. the "
    "user just says 'my account'), leave from_account_id unset rather than guessing "
    "— it will be resolved from the caller's logged-in session instead."
)

BankingAction = Literal["transfer", "balance_lookup"]

CLASSIFY_ACTION_SYSTEM_PROMPT = """Classify the banking request into exactly one of:

- transfer: an explicit request to move money from one account to another.
- balance_lookup: a request to check an account's current balance or state \
(e.g. "what is my balance", "how much is in account 5").

Pick exactly one."""

LOOKUP_EXTRACT_SYSTEM_PROMPT = (
    "Extract the account ID the user wants the balance for, if one is mentioned "
    "in the message or the prior conversation. There is no login/session system here — "
    "if no account ID is explicitly stated anywhere, leave it unset rather than guessing."
)


def _auth_headers(session_token: str | None = None) -> dict:
    """A per-user session token (when the caller is a logged-in end user)
    takes priority over the shared service key, so the backend can enforce
    per-user ownership instead of treating the request as a trusted service
    call. Falls back to BACKEND_API_KEY (e.g. Slack, which has no login)."""
    if session_token:
        return {"Authorization": f"Bearer {session_token}"}
    return {"Authorization": f"Bearer {BACKEND_API_KEY}"} if BACKEND_API_KEY else {}


class BankingServiceError(Exception):
    pass


class TransferParams(BaseModel):
    from_account_id: int | None = Field(
        default=None,
        description="The source account ID, if explicitly stated anywhere; unset if not (e.g. 'my account')",
    )
    to_account_id: int
    amount_cents: int = Field(description="transfer amount in integer minor units (cents)")


class BankingActionDecision(BaseModel):
    action: BankingAction = Field(description="The single best-matching banking action")


class AccountLookupParams(BaseModel):
    account_id: int | None = Field(
        default=None,
        description="The account ID to look up, if explicitly stated anywhere; unset if not",
    )


def build_default_llm() -> ChatOpenAI:
    return ChatOpenAI(model=os.environ.get("BANKING_MODEL", "gpt-4o-mini"), temperature=0)


def classify_banking_action(
    message: str, llm: ChatOpenAI | None = None, history: list[dict] | None = None
) -> BankingActionDecision:
    llm = llm or build_default_llm()
    structured_llm = llm.with_structured_output(BankingActionDecision)
    return structured_llm.invoke(
        [
            SystemMessage(content=CLASSIFY_ACTION_SYSTEM_PROMPT),
            *history_to_messages(history),
            HumanMessage(content=message),
        ]
    )


def extract_transfer_params(
    message: str, llm: ChatOpenAI | None = None, history: list[dict] | None = None
) -> TransferParams:
    llm = llm or build_default_llm()
    structured_llm = llm.with_structured_output(TransferParams)
    return structured_llm.invoke(
        [
            SystemMessage(content=EXTRACT_SYSTEM_PROMPT),
            *history_to_messages(history),
            HumanMessage(content=message),
        ]
    )


def extract_account_lookup_params(
    message: str, llm: ChatOpenAI | None = None, history: list[dict] | None = None
) -> AccountLookupParams:
    llm = llm or build_default_llm()
    structured_llm = llm.with_structured_output(AccountLookupParams)
    return structured_llm.invoke(
        [
            SystemMessage(content=LOOKUP_EXTRACT_SYSTEM_PROMPT),
            *history_to_messages(history),
            HumanMessage(content=message),
        ]
    )


def execute_transfer(
    from_account_id: int,
    to_account_id: int,
    amount: int,
    *,
    base_url: str = BACKEND_URL,
    session_token: str | None = None,
) -> dict:
    with httpx.Client(
        base_url=base_url, timeout=10.0, headers=_auth_headers(session_token)
    ) as client:
        resp = client.post(
            "/transfers",
            json={
                "from_account_id": from_account_id,
                "to_account_id": to_account_id,
                "amount": amount,
            },
        )
    if resp.status_code >= 400:
        raise BankingServiceError(resp.json().get("detail", resp.text))
    return resp.json()


def get_account(
    account_id: int, *, base_url: str = BACKEND_URL, session_token: str | None = None
) -> dict:
    with httpx.Client(
        base_url=base_url, timeout=10.0, headers=_auth_headers(session_token)
    ) as client:
        resp = client.get(f"/accounts/{account_id}")
    if resp.status_code == 404:
        raise BankingServiceError(f"account {account_id} not found")
    if resp.status_code >= 400:
        raise BankingServiceError(resp.json().get("detail", resp.text))
    return resp.json()


def get_my_accounts(session_token: str, *, base_url: str = BACKEND_URL) -> list[dict]:
    """Resolves a logged-in user's own accounts via the session token — this
    is what lets the chat answer "what's my balance" without asking for an
    account ID once the caller is actually logged in."""
    with httpx.Client(
        base_url=base_url, timeout=10.0, headers=_auth_headers(session_token)
    ) as client:
        resp = client.get("/users/me/accounts")
    if resp.status_code >= 400:
        raise BankingServiceError(resp.json().get("detail", resp.text))
    return resp.json()
