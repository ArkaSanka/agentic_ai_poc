from types import SimpleNamespace

from ai_engine.graph import GraphDependencies, build_graph


def _fake_router(intent):
    def _classify(message, history=None):
        return SimpleNamespace(intent=intent, reasoning="fake")

    return _classify


def test_routes_to_rag_documents():
    deps = GraphDependencies(
        store=object(),
        classify_intent=_fake_router("rag_documents"),
        answer_from_documents=lambda message, store, history=None: {
            "answer": "Max corporate loan threshold is $2,000,000.",
            "sources": ["loan_policy.md"],
        },
    )
    graph = build_graph(deps)

    result = graph.invoke({"message": "what is our max corporate loan threshold?"})

    assert result["intent"] == "rag_documents"
    assert "2,000,000" in result["response"]
    assert result["sources"] == ["loan_policy.md"]
    assert result["history"] == [
        {"role": "user", "content": "what is our max corporate loan threshold?"},
        {"role": "assistant", "content": "Max corporate loan threshold is $2,000,000."},
    ]


def test_routes_to_text_to_sql():
    deps = GraphDependencies(
        classify_intent=_fake_router("text_to_sql"),
        answer_analytics_question=lambda question, history=None: {
            "sql": "SELECT SUM(balance) FROM account",
            "rows": [{"sum": 500000}],
            "attempts": 1,
            "answer": "The total balance across all accounts is $5,000.00.",
        },
    )
    graph = build_graph(deps)

    result = graph.invoke({"message": "sum total balance across all USD accounts"})

    assert result["intent"] == "text_to_sql"
    assert result["response"] == "The total balance across all accounts is $5,000.00."
    assert result["rows"] == [{"sum": 500000}]


def test_routes_to_simplebank_service():
    params = SimpleNamespace(from_account_id=10, to_account_id=11, amount_cents=2500)
    deps = GraphDependencies(
        classify_intent=_fake_router("simplebank_service"),
        classify_banking_action=lambda message, history=None: SimpleNamespace(action="transfer"),
        extract_transfer_params=lambda message, history=None: params,
        execute_transfer=lambda from_id, to_id, amount, session_token=None: {
            "id": 1,
            "from_account_id": from_id,
            "to_account_id": to_id,
            "amount": amount,
        },
    )
    graph = build_graph(deps)

    result = graph.invoke(
        {"message": "transfer $25 from account 10 to account 11"}
    )

    assert result["intent"] == "simplebank_service"
    assert result["transfer_result"]["amount"] == 2500
    assert "account 10 to account 11" in result["response"]


def test_transfer_without_from_account_and_no_session_asks_for_clarification():
    params = SimpleNamespace(from_account_id=None, to_account_id=11, amount_cents=2500)
    deps = GraphDependencies(
        classify_intent=_fake_router("simplebank_service"),
        classify_banking_action=lambda message, history=None: SimpleNamespace(action="transfer"),
        extract_transfer_params=lambda message, history=None: params,
    )
    graph = build_graph(deps)

    result = graph.invoke({"message": "transfer $25 from my account to account 11"})

    assert "specify your account" in result["response"].lower()
    assert "transfer_result" not in result


def test_transfer_without_from_account_resolves_single_owned_account():
    params = SimpleNamespace(from_account_id=None, to_account_id=11, amount_cents=2500)
    deps = GraphDependencies(
        classify_intent=_fake_router("simplebank_service"),
        classify_banking_action=lambda message, history=None: SimpleNamespace(action="transfer"),
        extract_transfer_params=lambda message, history=None: params,
        get_my_accounts=lambda session_token: [{"id": 3, "balance": 50000, "currency": "USD"}],
        execute_transfer=lambda from_id, to_id, amount, session_token=None: {
            "id": 9,
            "from_account_id": from_id,
            "to_account_id": to_id,
            "amount": amount,
        },
    )
    graph = build_graph(deps)

    result = graph.invoke(
        {
            "message": "transfer $25 from my account to account 11",
            "session_token": "fake-session-token",
        }
    )

    assert "account 3 to account 11" in result["response"]
    assert result["transfer_result"]["id"] == 9


def test_transfer_without_from_account_and_multiple_owned_accounts_asks_which_one():
    params = SimpleNamespace(from_account_id=None, to_account_id=11, amount_cents=2500)
    deps = GraphDependencies(
        classify_intent=_fake_router("simplebank_service"),
        classify_banking_action=lambda message, history=None: SimpleNamespace(action="transfer"),
        extract_transfer_params=lambda message, history=None: params,
        get_my_accounts=lambda session_token: [
            {"id": 3, "balance": 50000, "currency": "USD"},
            {"id": 4, "balance": 500, "currency": "USD"},
        ],
    )
    graph = build_graph(deps)

    result = graph.invoke(
        {
            "message": "transfer $25 from my account to account 11",
            "session_token": "fake-session-token",
        }
    )

    assert "account 3" in result["response"]
    assert "account 4" in result["response"]
    assert "transfer_result" not in result


def test_routes_to_balance_lookup():
    deps = GraphDependencies(
        classify_intent=_fake_router("simplebank_service"),
        classify_banking_action=lambda message, history=None: SimpleNamespace(
            action="balance_lookup"
        ),
        extract_account_lookup_params=lambda message, history=None: SimpleNamespace(
            account_id=2
        ),
        get_account=lambda account_id, session_token=None: {
            "account": {"id": account_id, "balance": 10000, "currency": "USD"}
        },
    )
    graph = build_graph(deps)

    result = graph.invoke({"message": "what is my balance for account 2?"})

    assert result["intent"] == "simplebank_service"
    assert "100.00 USD" in result["response"]
    assert "transfer_result" not in result


def test_balance_lookup_without_account_id_asks_for_clarification():
    deps = GraphDependencies(
        classify_intent=_fake_router("simplebank_service"),
        classify_banking_action=lambda message, history=None: SimpleNamespace(
            action="balance_lookup"
        ),
        extract_account_lookup_params=lambda message, history=None: SimpleNamespace(
            account_id=None
        ),
    )
    graph = build_graph(deps)

    result = graph.invoke({"message": "what is my balance?"})

    assert "which account" in result["response"].lower()


def test_balance_lookup_with_session_token_resolves_own_account():
    deps = GraphDependencies(
        classify_intent=_fake_router("simplebank_service"),
        classify_banking_action=lambda message, history=None: SimpleNamespace(
            action="balance_lookup"
        ),
        extract_account_lookup_params=lambda message, history=None: SimpleNamespace(
            account_id=None
        ),
        get_my_accounts=lambda session_token: [
            {"id": 7, "balance": 25000, "currency": "USD"}
        ],
    )
    graph = build_graph(deps)

    result = graph.invoke(
        {"message": "what is my balance?", "session_token": "fake-session-token"}
    )

    assert "250.00 USD" in result["response"]


def test_balance_lookup_with_session_token_lists_multiple_accounts():
    deps = GraphDependencies(
        classify_intent=_fake_router("simplebank_service"),
        classify_banking_action=lambda message, history=None: SimpleNamespace(
            action="balance_lookup"
        ),
        extract_account_lookup_params=lambda message, history=None: SimpleNamespace(
            account_id=None
        ),
        get_my_accounts=lambda session_token: [
            {"id": 7, "balance": 25000, "currency": "USD"},
            {"id": 8, "balance": 500, "currency": "USD"},
        ],
    )
    graph = build_graph(deps)

    result = graph.invoke(
        {"message": "what is my balance?", "session_token": "fake-session-token"}
    )

    assert "account 7" in result["response"]
    assert "account 8" in result["response"]


def test_routes_to_web_search():
    deps = GraphDependencies(
        classify_intent=_fake_router("web_search"),
        answer_from_web=lambda message, history=None: {
            "answer": "The current Fed funds rate is 4.5%.",
            "sources": ["https://example.com/fed-rate"],
        },
    )
    graph = build_graph(deps)

    result = graph.invoke({"message": "what's the current fed funds rate?"})

    assert result["intent"] == "web_search"
    assert "4.5%" in result["response"]


def test_history_accumulates_across_a_second_turn():
    deps = GraphDependencies(
        store=object(),
        classify_intent=_fake_router("rag_documents"),
        answer_from_documents=lambda message, store, history=None: {
            "answer": "Max corporate loan threshold is $2,000,000.",
            "sources": ["loan_policy.md"],
        },
    )
    graph = build_graph(deps)

    first = graph.invoke({"message": "what is our max corporate loan threshold?"})
    second = graph.invoke(
        {"message": "and for personal loans?", "history": first["history"]}
    )

    assert second["history"] == [
        {"role": "user", "content": "what is our max corporate loan threshold?"},
        {"role": "assistant", "content": "Max corporate loan threshold is $2,000,000."},
        {"role": "user", "content": "and for personal loans?"},
        {"role": "assistant", "content": "Max corporate loan threshold is $2,000,000."},
    ]
