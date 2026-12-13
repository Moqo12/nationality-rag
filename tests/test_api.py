from fastapi.testclient import TestClient

from nationality_rag.api.app import create_app
from nationality_rag.api.auth import InvalidToken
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
    return TestClient(create_app(lambda _store: agent, lambda: None, lambda: None))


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
    """In-memory stand-in for PostgresConversations."""

    def __init__(self):
        self.owners, self.titles, self.saved = {}, {}, {}
        self.touched, self.feedback, self.cleanups = [], [], 0

    def claim(self, conversation_id, user_id):
        if conversation_id in self.owners and self.owners[conversation_id] != user_id:
            return False
        self.owners.setdefault(conversation_id, user_id)
        self.touched.append(conversation_id)
        return True

    def create(self, user_id):
        conversation_id = f"c{len(self.owners) + 1}"
        self.owners[conversation_id] = user_id
        return conversation_id

    def record_turn(self, conversation_id, question, response, title):
        self.saved.setdefault(conversation_id, []).append(
            {"question": question, "response": response}
        )
        self.titles.setdefault(conversation_id, title)

    def get(self, user_id, conversation_id):
        if self.owners.get(conversation_id, "nobody") != user_id:
            return None
        return {
            "conversation_id": conversation_id,
            "title": self.titles.get(conversation_id),
            "last_active": "2026-12-13T12:00:00+00:00",
        }

    def list_for(self, user_id):
        return [self.get(user_id, c) for c, owner in self.owners.items() if owner == user_id]

    def turns(self, user_id, conversation_id):
        if self.get(user_id, conversation_id) is None:
            return None
        return self.saved.get(conversation_id, [])

    def rename(self, user_id, conversation_id, title):
        if self.get(user_id, conversation_id) is None:
            return False
        self.titles[conversation_id] = title
        return True

    def delete(self, user_id, conversation_id):
        if self.get(user_id, conversation_id) is None:
            return False
        del self.owners[conversation_id]
        self.saved.pop(conversation_id, None)
        return True

    def delete_user(self, user_id):
        owned = [c for c, owner in self.owners.items() if owner == user_id]
        for conversation_id in owned:
            self.delete(user_id, conversation_id)
        return len(owned)

    def record_feedback(self, conversation_id, rating, answer):
        self.feedback.append((conversation_id, rating, answer))

    def delete_expired(self):
        self.cleanups += 1
        return 0


class _Auth:
    """Accepts "token-<name>" as the token of user <name>."""

    url = "https://project.supabase.co"
    publishable_key = "sb_publishable_test"

    def __init__(self):
        self.deleted = []

    def user_id(self, token):
        if not token.startswith("token-"):
            raise InvalidToken
        return token.removeprefix("token-")

    def delete_user(self, user_id):
        self.deleted.append(user_id)


def _signed_in_client(store=None, auth=None):
    store = store or _Conversations()
    return TestClient(create_app(lambda _store: _Agent(), lambda: store, lambda: auth or _Auth()))


def _as(user):
    return {"Authorization": f"Bearer token-{user}"}


def test_conversations_are_tracked_and_cleaned_up_at_most_hourly(monkeypatch):
    # A machine that booted a minute ago must still clean up on the first request.
    monkeypatch.setattr("nationality_rag.api.app.time.monotonic", lambda: 60.0)
    store = _Conversations()
    client = TestClient(create_app(lambda _store: _Agent(), lambda: store, lambda: None))
    for _ in range(2):
        client.post("/api/chat", json={"question": "Who?", "conversation_id": "thread-1"})
    assert store.touched == ["thread-1", "thread-1"]
    assert store.cleanups == 1


def test_meta_offers_sign_in_only_when_it_is_set_up():
    assert _client(_Agent()).get("/api/meta").json()["auth"] is None
    sign_in = _signed_in_client().get("/api/meta").json()["auth"]
    assert sign_in == {
        "url": "https://project.supabase.co",
        "publishable_key": "sb_publishable_test",
    }


def test_bad_tokens_are_rejected_and_history_needs_sign_in():
    client = _signed_in_client()
    assert client.get("/api/conversations").status_code == 401
    bad = {"Authorization": "Bearer forged"}
    assert client.get("/api/conversations", headers=bad).status_code == 401
    assert client.post("/api/chat", json={"question": "Who?"}, headers=bad).status_code == 401
    # Signing in is optional for asking questions.
    assert client.post("/api/chat", json={"question": "Who?"}).status_code == 200


def test_signed_in_answers_are_saved_with_personal_details_removed():
    store = _Conversations()
    client = _signed_in_client(store)
    conversation = client.post("/api/conversations", headers=_as("alice")).json()
    body = {"question": "Can jo@example.com apply?", "conversation_id": conversation["id"]}
    client.post("/api/chat/stream", json=body, headers=_as("alice"))

    listed = client.get("/api/conversations", headers=_as("alice")).json()["conversations"]
    assert [(c["id"], c["title"]) for c in listed] == [(conversation["id"], "Can [removed] apply?")]
    turns = client.get(f"/api/conversations/{conversation['id']}/turns", headers=_as("alice"))
    [turn] = turns.json()["turns"]
    assert turn["question"] == "Can [removed] apply?"
    assert turn["response"]["answer"] == "Yes [1]." and turn["response"]["sources"]


def test_signed_out_answers_are_not_saved():
    store = _Conversations()
    _signed_in_client(store).post("/api/chat", json={"question": "Who?"})
    assert store.saved == {}


def test_only_the_owner_can_use_a_conversation():
    store = _Conversations()
    client = _signed_in_client(store)
    conversation_id = client.post("/api/conversations", headers=_as("alice")).json()["id"]
    path = f"/api/conversations/{conversation_id}"
    ask = {"question": "Who?", "conversation_id": conversation_id}

    for headers in (_as("bob"), {}):  # another user, or signed out
        assert client.post("/api/chat", json=ask, headers=headers).status_code == 404
        assert client.post("/api/chat/stream", json=ask, headers=headers).status_code == 404
    assert client.get(path, headers=_as("bob")).status_code == 404
    assert client.get(f"{path}/turns", headers=_as("bob")).status_code == 404
    assert client.patch(path, json={"title": "x"}, headers=_as("bob")).status_code == 404
    assert client.delete(path, headers=_as("bob")).status_code == 404
    assert client.get("/api/conversations", headers=_as("bob")).json() == {"conversations": []}

    assert client.post("/api/chat", json=ask, headers=_as("alice")).status_code == 200
    assert client.patch(path, json={"title": "Mine"}, headers=_as("alice")).status_code == 200
    assert client.get(path, headers=_as("alice")).json()["title"] == "Mine"
    assert client.delete(path, headers=_as("alice")).status_code == 200
    assert client.get(path, headers=_as("alice")).status_code == 404


def test_deleting_an_account_removes_its_conversations_then_the_account():
    store, auth = _Conversations(), _Auth()
    client = _signed_in_client(store, auth)
    for user in ("alice", "alice", "bob"):
        client.post("/api/conversations", headers=_as(user))
    assert client.delete("/api/account", headers=_as("alice")).json() == {"deleted": True}
    assert list(store.owners.values()) == ["bob"]
    assert auth.deleted == ["alice"]


def test_signed_in_users_are_limited_per_account_not_per_address(monkeypatch):
    monkeypatch.setattr("nationality_rag.api.app.settings.api_questions_per_minute", 1)
    client = _signed_in_client()
    ask = {"question": "Who?"}
    assert client.post("/api/chat", json=ask, headers=_as("alice")).status_code == 200
    assert client.post("/api/chat", json=ask, headers=_as("alice")).status_code == 429
    # Same address, different account.
    assert client.post("/api/chat", json=ask, headers=_as("bob")).status_code == 200


def test_conversation_ids_must_be_simple_tokens():
    client = _client(_Agent())
    bad = client.post("/api/chat", json={"question": "Who?", "conversation_id": "a b;drop"})
    assert bad.status_code == 422


def test_feedback_is_stored_with_personal_details_removed():
    store = _Conversations()
    client = TestClient(create_app(lambda _store: _Agent(), lambda: store, lambda: None))
    body = {"conversation_id": "t1", "rating": "negative", "answer": "Email jo@example.com [1]."}
    assert client.post("/api/feedback", json=body).json() == {"stored": True}
    assert store.feedback == [("t1", "negative", "Email [removed] [1].")]
    body["rating"] = "meh"
    assert client.post("/api/feedback", json=body).status_code == 422
