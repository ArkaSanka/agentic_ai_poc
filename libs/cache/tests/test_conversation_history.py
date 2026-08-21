from cache.redis_client import build_redis_client, load_conversation_history, save_conversation_history

REDIS_URL = "redis://localhost:6379"


def test_round_trips_history():
    client = build_redis_client(REDIS_URL)
    thread_id = "test-thread-1"
    client.delete(f"conversation:{thread_id}")

    assert load_conversation_history(client, thread_id) == []

    history = [
        {"role": "user", "content": "what is my balance?"},
        {"role": "assistant", "content": "your balance is $50.00"},
    ]
    save_conversation_history(client, thread_id, history)

    assert load_conversation_history(client, thread_id) == history
    client.delete(f"conversation:{thread_id}")


def test_trims_to_max_turns_stored():
    client = build_redis_client(REDIS_URL)
    thread_id = "test-thread-2"
    client.delete(f"conversation:{thread_id}")

    long_history = [{"role": "user", "content": str(i)} for i in range(30)]
    save_conversation_history(client, thread_id, long_history)

    loaded = load_conversation_history(client, thread_id)
    assert len(loaded) == 20
    assert loaded[-1]["content"] == "29"
    client.delete(f"conversation:{thread_id}")


def test_ttl_is_set():
    client = build_redis_client(REDIS_URL)
    thread_id = "test-thread-3"
    client.delete(f"conversation:{thread_id}")

    save_conversation_history(client, thread_id, [{"role": "user", "content": "hi"}])

    ttl = client.ttl(f"conversation:{thread_id}")
    assert 0 < ttl <= 3600
    client.delete(f"conversation:{thread_id}")
