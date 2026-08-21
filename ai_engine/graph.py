import operator
from dataclasses import dataclass, field
from typing import Annotated, Any, Callable, TypedDict

from langgraph.graph import END, StateGraph
from opentelemetry import trace

from ai_engine.nodes.banking import (
    BankingServiceError,
    classify_banking_action,
    execute_transfer,
    extract_account_lookup_params,
    extract_transfer_params,
    get_account,
    get_my_accounts,
)
from ai_engine.nodes.rag import answer_from_documents
from ai_engine.nodes.text_to_sql import TextToSQLError, answer_analytics_question
from ai_engine.nodes.web_search import answer_from_web
from ai_engine.retrieval.qdrant_store import QdrantStore
from ai_engine.router import classify_intent
from ai_engine.safety.sql_guard import SecurityViolationError

tracer = trace.get_tracer("ai_engine.graph")


class BankAssistantState(TypedDict, total=False):
    message: str
    thread_id: str
    intent: str
    response: str
    sources: list[str]
    sql: str
    rows: list[dict]
    transfer_result: dict
    error: str
    history: Annotated[list[dict], operator.add]
    session_token: str


@dataclass
class GraphDependencies:
    """Every LLM/IO call the graph makes, injectable for testing without
    real API keys or live services."""

    store: QdrantStore = field(default_factory=QdrantStore)
    classify_intent: Callable[..., Any] = classify_intent
    answer_from_documents: Callable[..., Any] = answer_from_documents
    answer_analytics_question: Callable[..., Any] = answer_analytics_question
    classify_banking_action: Callable[..., Any] = classify_banking_action
    extract_transfer_params: Callable[..., Any] = extract_transfer_params
    execute_transfer: Callable[..., Any] = execute_transfer
    extract_account_lookup_params: Callable[..., Any] = extract_account_lookup_params
    get_account: Callable[..., Any] = get_account
    get_my_accounts: Callable[..., Any] = get_my_accounts
    answer_from_web: Callable[..., Any] = answer_from_web


def build_graph(deps: GraphDependencies | None = None):
    deps = deps or GraphDependencies()

    def _new_turns(state: BankAssistantState, answer: str) -> list[dict]:
        return [
            {"role": "user", "content": state["message"]},
            {"role": "assistant", "content": answer},
        ]

    def router_node(state: BankAssistantState) -> BankAssistantState:
        with tracer.start_as_current_span("router") as span:
            decision = deps.classify_intent(state["message"], history=state.get("history"))
            span.set_attribute("bank.intent", decision.intent)
            return {"intent": decision.intent}

    def rag_node(state: BankAssistantState) -> BankAssistantState:
        with tracer.start_as_current_span("rag_documents") as span:
            result = deps.answer_from_documents(
                state["message"], deps.store, history=state.get("history")
            )
            span.set_attribute("bank.rag.source_count", len(result["sources"]))
            span.set_attribute("bank.rag.sources", result["sources"])
            return {
                "response": result["answer"],
                "sources": result["sources"],
                "history": _new_turns(state, result["answer"]),
            }

    def sql_node(state: BankAssistantState) -> BankAssistantState:
        with tracer.start_as_current_span("text_to_sql") as span:
            try:
                result = deps.answer_analytics_question(
                    state["message"], history=state.get("history")
                )
            except SecurityViolationError as exc:
                span.add_event(
                    "sql_safety_violation",
                    {"bank.sql.blocked_command": exc.command},
                )
                span.set_attribute("bank.sql.blocked", True)
                answer = f"I couldn't safely answer that: {exc}"
                return {"response": answer, "error": str(exc), "history": _new_turns(state, answer)}
            except TextToSQLError as exc:
                span.set_attribute("bank.sql.failed", True)
                answer = f"I couldn't safely answer that: {exc}"
                return {"response": answer, "error": str(exc), "history": _new_turns(state, answer)}
            span.set_attribute("bank.sql.attempts", result["attempts"])
            span.set_attribute("bank.sql.statement", result["sql"])
            span.set_attribute("bank.sql.row_count", len(result["rows"]))
            answer = result["answer"]
            return {
                "response": answer,
                "sql": result["sql"],
                "rows": result["rows"],
                "history": _new_turns(state, answer),
            }

    def _balance_lookup(state: BankAssistantState, span) -> BankAssistantState:
        session_token = state.get("session_token")
        lookup = deps.extract_account_lookup_params(state["message"], history=state.get("history"))

        if lookup.account_id is None:
            if session_token:
                try:
                    accounts = deps.get_my_accounts(session_token)
                except BankingServiceError as exc:
                    span.set_attribute("bank.lookup.failed", True)
                    answer = f"Couldn't look up your accounts: {exc}"
                    return {
                        "response": answer,
                        "error": str(exc),
                        "history": _new_turns(state, answer),
                    }

                if not accounts:
                    answer = "You don't have any accounts yet."
                    return {"response": answer, "history": _new_turns(state, answer)}

                if len(accounts) == 1:
                    account = accounts[0]
                    answer = (
                        f"Your account {account['id']} balance is "
                        f"{account['balance'] / 100:.2f} {account['currency']}."
                    )
                    return {"response": answer, "history": _new_turns(state, answer)}

                span.set_attribute("bank.lookup.multiple_accounts", True)
                listing = ", ".join(
                    f"account {a['id']} ({a['balance'] / 100:.2f} {a['currency']})"
                    for a in accounts
                )
                answer = f"You have multiple accounts: {listing}. Which one would you like?"
                return {"response": answer, "history": _new_turns(state, answer)}

            answer = "I don't know which account that is — please include the account ID."
            span.set_attribute("bank.lookup.missing_account_id", True)
            return {"response": answer, "history": _new_turns(state, answer)}

        span.set_attribute("bank.lookup.account_id", lookup.account_id)
        try:
            result = deps.get_account(lookup.account_id, session_token=session_token)
        except BankingServiceError as exc:
            span.set_attribute("bank.lookup.failed", True)
            answer = f"Couldn't look up that account: {exc}"
            return {"response": answer, "error": str(exc), "history": _new_turns(state, answer)}

        account = result["account"]
        answer = (
            f"Account {account['id']} balance is "
            f"{account['balance'] / 100:.2f} {account['currency']}."
        )
        return {"response": answer, "history": _new_turns(state, answer)}

    def _resolve_from_account_id(state: BankAssistantState, span) -> tuple[int | None, dict | None]:
        """Returns (from_account_id, early_return_state). early_return_state is
        set (and from_account_id is None) when the source account is ambiguous
        and the caller needs to clarify rather than have a guessed account ID
        blow up as a confusing 'not your account' error from the backend."""
        session_token = state.get("session_token")
        if not session_token:
            span.set_attribute("bank.transfer.missing_from_account_id", True)
            answer = "Please specify your account to transfer from (e.g. account 3)."
            return None, {"response": answer, "history": _new_turns(state, answer)}

        try:
            accounts = deps.get_my_accounts(session_token)
        except BankingServiceError as exc:
            span.set_attribute("bank.transfer.failed", True)
            answer = f"Couldn't look up your accounts: {exc}"
            return None, {"response": answer, "error": str(exc), "history": _new_turns(state, answer)}

        if len(accounts) == 1:
            return accounts[0]["id"], None

        if not accounts:
            answer = "You don't have any accounts to transfer from."
            return None, {"response": answer, "history": _new_turns(state, answer)}

        span.set_attribute("bank.transfer.multiple_accounts", True)
        listing = ", ".join(f"account {a['id']}" for a in accounts)
        answer = f"Please specify which of your accounts to transfer from: {listing}."
        return None, {"response": answer, "history": _new_turns(state, answer)}

    def _transfer(state: BankAssistantState, span) -> BankAssistantState:
        try:
            params = deps.extract_transfer_params(state["message"], history=state.get("history"))

            if params.from_account_id is None:
                from_account_id, early_return = _resolve_from_account_id(state, span)
                if early_return is not None:
                    return early_return
            else:
                from_account_id = params.from_account_id

            span.set_attribute("bank.transfer.from_account_id", from_account_id)
            span.set_attribute("bank.transfer.to_account_id", params.to_account_id)
            result = deps.execute_transfer(
                from_account_id,
                params.to_account_id,
                params.amount_cents,
                session_token=state.get("session_token"),
            )
        except BankingServiceError as exc:
            span.set_attribute("bank.transfer.failed", True)
            answer = f"Transfer failed: {exc}"
            return {"response": answer, "error": str(exc), "history": _new_turns(state, answer)}
        answer = (
            f"Transferred {params.amount_cents / 100:.2f} from account "
            f"{from_account_id} to account {params.to_account_id} "
            f"(transaction #{result['id']})."
        )
        return {
            "response": answer,
            "transfer_result": result,
            "history": _new_turns(state, answer),
        }

    def banking_node(state: BankAssistantState) -> BankAssistantState:
        with tracer.start_as_current_span("simplebank_service") as span:
            decision = deps.classify_banking_action(state["message"], history=state.get("history"))
            span.set_attribute("bank.action", decision.action)
            if decision.action == "balance_lookup":
                return _balance_lookup(state, span)
            return _transfer(state, span)

    def web_search_node(state: BankAssistantState) -> BankAssistantState:
        with tracer.start_as_current_span("web_search") as span:
            result = deps.answer_from_web(state["message"], history=state.get("history"))
            span.set_attribute("bank.web_search.source_count", len(result.get("sources", [])))
            return {
                "response": result["answer"],
                "sources": result.get("sources", []),
                "history": _new_turns(state, result["answer"]),
            }

    workflow = StateGraph(BankAssistantState)
    workflow.add_node("router", router_node)
    workflow.add_node("rag_documents", rag_node)
    workflow.add_node("text_to_sql", sql_node)
    workflow.add_node("simplebank_service", banking_node)
    workflow.add_node("web_search", web_search_node)

    workflow.set_entry_point("router")
    workflow.add_conditional_edges(
        "router",
        lambda state: state["intent"],
        {
            "rag_documents": "rag_documents",
            "text_to_sql": "text_to_sql",
            "simplebank_service": "simplebank_service",
            "web_search": "web_search",
        },
    )
    workflow.add_edge("rag_documents", END)
    workflow.add_edge("text_to_sql", END)
    workflow.add_edge("simplebank_service", END)
    workflow.add_edge("web_search", END)

    return workflow.compile()
