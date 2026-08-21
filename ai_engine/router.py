import os
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from ai_engine.history import history_to_messages

Intent = Literal["rag_documents", "text_to_sql", "simplebank_service", "web_search"]

ROUTER_SYSTEM_PROMPT = """You are the intent router for a banking assistant. Classify the user's message into exactly one of:

- rag_documents: questions about internal policy, terms of service, or banking guidelines (answerable from our own documents).
- text_to_sql: analytical/aggregate questions about data in the banking database (balances, counts, sums across users/accounts).
- simplebank_service: explicit requests to perform a banking transaction (e.g. transfer money) or look up a specific account's live state.
- web_search: general banking/finance questions NOT about our internal policies or our own data (e.g. current interest rates, external regulations, general financial advice).

Pick exactly one intent. When in doubt between rag_documents and web_search, prefer rag_documents only if the question could plausibly be answered by an internal policy document; otherwise web_search."""


class RouteDecision(BaseModel):
    intent: Intent = Field(description="The single best-matching intent category")
    reasoning: str = Field(description="One sentence justification")


def build_default_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=os.environ.get("ROUTER_MODEL", "gpt-4o-mini"),
        temperature=0,
    )


def classify_intent(
    message: str, llm: ChatOpenAI | None = None, history: list[dict] | None = None
) -> RouteDecision:
    llm = llm or build_default_llm()
    structured_llm = llm.with_structured_output(RouteDecision)
    return structured_llm.invoke(
        [SystemMessage(content=ROUTER_SYSTEM_PROMPT), *history_to_messages(history), HumanMessage(content=message)]
    )
