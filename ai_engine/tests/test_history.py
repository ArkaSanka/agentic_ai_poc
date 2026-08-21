from langchain_core.messages import AIMessage, HumanMessage

from ai_engine.history import MAX_HISTORY_TURNS_IN_PROMPT, history_to_messages


def test_empty_or_none_history_returns_no_messages():
    assert history_to_messages(None) == []
    assert history_to_messages([]) == []


def test_renders_user_and_assistant_turns_in_order():
    history = [
        {"role": "user", "content": "what is my balance?"},
        {"role": "assistant", "content": "your balance is $50.00"},
    ]

    messages = history_to_messages(history)

    assert messages == [
        HumanMessage(content="what is my balance?"),
        AIMessage(content="your balance is $50.00"),
    ]


def test_caps_to_most_recent_turns_in_prompt():
    history = [{"role": "user", "content": str(i)} for i in range(MAX_HISTORY_TURNS_IN_PROMPT + 5)]

    messages = history_to_messages(history)

    assert len(messages) == MAX_HISTORY_TURNS_IN_PROMPT
    assert messages[-1].content == str(MAX_HISTORY_TURNS_IN_PROMPT + 4)
