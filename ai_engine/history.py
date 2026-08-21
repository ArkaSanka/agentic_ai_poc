from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

MAX_HISTORY_TURNS_IN_PROMPT = 6


def history_to_messages(history: list[dict] | None) -> list[BaseMessage]:
    """Renders stored [{"role": "user"|"assistant", "content": ...}] turns as
    LangChain messages, most recent MAX_HISTORY_TURNS_IN_PROMPT only — full
    history is capped separately in storage (see libs/cache/redis_client.py),
    this caps what actually goes into a single prompt."""
    if not history:
        return []
    recent = history[-MAX_HISTORY_TURNS_IN_PROMPT:]
    messages: list[BaseMessage] = []
    for turn in recent:
        if turn.get("role") == "user":
            messages.append(HumanMessage(content=turn["content"]))
        else:
            messages.append(AIMessage(content=turn["content"]))
    return messages
