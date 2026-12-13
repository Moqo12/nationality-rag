from fastapi.testclient import TestClient

from nationality_rag.api.app import create_app
from nationality_rag.api.limits import RateLimiter
from nationality_rag.core.domain import Answer, Chunk, Source

_CHUNK = Chunk("c1", "d1", "BNA 1981", "Section 1", "A person born...", "http://x", "2025")


class _Agent:
    def __init__(self, error=None):
        self.error = error

    def ask(self, question, *, conversation_id):
        if self.error:
            raise self.error
        return Answer("Yes [1].", (Source(1, _CHUNK),), question=question)

    def stream(self, question, *, conversation_id):
        if self.error:
            raise self.error
        yield "Yes"
        yield self.ask(question, conversation_id=conversation_id)


def _client(agent):
    return TestClient(create_app(lambda _store: agent, lambda: None))


def test_chat_returns_answer_sources_and_a_conversation_id():
    body = _client(_Agent()).post("/api/chat", json={"question": "Who?"}).json()
    assert body["answer"] == "Yes [1]."
    assert body["read_as"] is None
    assert body["sources"][0]["section"] == "Section 1"
    assert body["conversation_id"]


def test_chat_rejects_blank_and_oversized_questions():
    client = _client(_Agent())
    for question in ("", "   ", "x" * 501):
        assert client.post("/api/chat", json={"question": question}).status_code == 422


def test_errors_do_not_leak_details():
    client = _client(_Agent(RuntimeError("secret-host:6333")))
    response = client.post("/api/chat", json={"question": "Who?"})
    assert response.status_code == 502
    assert "secret-host" not in response.text


def test_rate_limiter_limits_per_client_and_in_total():
    now = [0.0]
    limiter = RateLimiter(per_minute=1, per_day_total=2, clock=lambda: now[0])
    assert limiter.allow("a")
    assert not limiter.allow("a")  # per minute
    assert limiter.allow("b")
    assert not limiter.allow("c")  # daily total
    now[0] = 24 * 60 * 60
    assert limiter.allow("a")


def test_stream_sends_text_then_done():
    import json

    lines = _client(_Agent()).post("/api/chat/stream", json={"question": "Who?"}).text.splitlines()
    events = [json.loads(line) for line in lines]
    assert events[0] == {"type": "text", "text": "Yes"}
    assert events[-1]["type"] == "done" and events[-1]["sources"][0]["number"] == 1


def test_stream_errors_do_not_leak_details():
    response = _client(_Agent(RuntimeError("secret-host"))).post(
        "/api/chat/stream", json={"question": "Who?"}
    )
    assert '"type": "error"' in response.text and "secret-host" not in response.text


class _Conversations:
    def __init__(self):
        self.touched, self.feedback, self.cleanups = [], [], 0

    def touch(self, conversation_id):
        self.touched.append(conversation_id)

    def record_feedback(self, conversation_id, rating, answer):
        self.feedback.append((conversation_id, rating, answer))

    def delete_expired(self):
        self.cleanups += 1
        return 0


def test_conversations_are_tracked_and_cleaned_up_at_most_hourly(monkeypatch):
    # A machine that booted a minute ago must still clean up on the first request.
    monkeypatch.setattr("nationality_rag.api.app.time.monotonic", lambda: 60.0)
    store = _Conversations()
    client = TestClient(create_app(lambda _store: _Agent(), lambda: store))
    for _ in range(2):
        client.post("/api/chat", json={"question": "Who?", "conversation_id": "thread-1"})
    assert store.touched == ["thread-1", "thread-1"]
    assert store.cleanups == 1


def test_conversation_ids_must_be_simple_tokens():
    client = _client(_Agent())
    bad = client.post("/api/chat", json={"question": "Who?", "conversation_id": "a b;drop"})
    assert bad.status_code == 422


def test_feedback_is_stored_with_personal_details_removed():
    store = _Conversations()
    client = TestClient(create_app(lambda _store: _Agent(), lambda: store))
    body = {"conversation_id": "t1", "rating": "negative", "answer": "Email jo@example.com [1]."}
    assert client.post("/api/feedback", json=body).json() == {"stored": True}
    assert store.feedback == [("t1", "negative", "Email [removed] [1].")]
    body["rating"] = "meh"
    assert client.post("/api/feedback", json=body).status_code == 422
