from fastapi.testclient import TestClient

from nationality_rag.api import app as api
from nationality_rag.core.domain import Chunk, Hit
from nationality_rag.generation import guards, steps
from nationality_rag.generation.graph import GraphAgent

_CHUNK = Chunk("c1", "d1", "BNA 1981", "Section 40", "Deprivation...", "http://x", "2025")


def test_personal_details_are_removed():
    question = (
        "My BRP is ZU1234567, NI QQ 12 34 56 C, passport 123456789, email a.b@example.com. Also "
        "phone 07700 900123, postcode SW1A 1AA. Section 40 since 1983?"
    )
    redacted, found = guards.redact_personal_details(question)
    assert found
    for detail in (
        "ZU1234567",
        "QQ 12 34 56 C",
        "123456789",
        "a.b@example.com",
        "07700 900123",
        "SW1A 1AA",
    ):
        assert detail not in redacted, detail
    assert "Section 40 since 1983?" in redacted  # legal references and years are kept
    assert "[removed]. Also" in redacted  # punctuation after an email survives


def test_ordinary_questions_are_untouched():
    question = "Can a US citizen born in 1982 register under section 4(2)?"
    assert guards.redact_personal_details(question) == (question, False)
    assert not guards.is_about_own_case(question)
    assert guards.is_about_own_case("Can my wife apply?")


class _Store:
    def __init__(self, score):
        self.score = score

    def search(self, vector, *, limit):
        return [Hit(_CHUNK, self.score)]


class _Embedder:
    def embed_query(self, question):
        return [1.0]


class _LLM:
    def __init__(self, reply="Yes [1]."):
        self.reply = reply
        self.prompts = []

    def generate(self, *, system, prompt):
        self.prompts.append(prompt)
        return self.reply

    def stream(self, *, system, prompt):
        yield self.generate(system=system, prompt=prompt)


def test_low_relevance_is_refused_without_a_model_call():
    llm = _LLM()
    answer = GraphAgent(_Embedder(), _Store(0.5), llm, min_relevance=0.6).ask("Pizza?")
    assert answer.refused and not llm.prompts


def test_the_model_never_sees_personal_details_and_notices_are_added():
    llm = _LLM()
    answer = GraphAgent(_Embedder(), _Store(0.9), llm).ask("My ref is B1234567, can I apply?")
    assert "B1234567" not in llm.prompts[0]
    assert answer.notices == (guards.REDACTION_NOTICE, guards.ADVISER_NOTICE)


def test_requests_to_deceive_get_a_fixed_reply_and_the_marker_is_never_streamed():
    agent = GraphAgent(_Embedder(), _Store(0.9), _LLM("DECLINE"))
    events = list(agent.stream("How do I hide a conviction?"))
    assert len(events) == 1
    assert events[0].refused and events[0].text == steps.DECLINED


def test_visitor_address_comes_from_the_trusted_proxy(monkeypatch):
    class _Agent:
        def ask(self, question, *, conversation_id):
            return steps.introduce()

    monkeypatch.setattr(api.settings, "trusted_proxy_hops", 1)
    monkeypatch.setattr(api.settings, "api_questions_per_minute", 1)
    client = TestClient(api.create_app(lambda _store: _Agent(), lambda: None))

    def ask(forwarded):
        headers = {"X-Forwarded-For": forwarded}
        return client.post("/api/chat", json={"question": "hi"}, headers=headers).status_code

    assert ask("1.1.1.1") == 200
    assert ask("1.1.1.1") == 429  # same visitor
    assert ask("1.1.1.1, 2.2.2.2") == 200  # a spoofed left-hand entry is ignored
    assert ask("9.9.9.9, 2.2.2.2") == 429


def test_refusals_of_unrelated_questions_get_no_adviser_notice():
    answer = GraphAgent(_Embedder(), _Store(0.5), _LLM(), min_relevance=0.6).ask("Tell me a joke")
    assert answer.refused and answer.notices == ()


def test_personal_details_are_never_stored_in_the_conversation():
    from langgraph.checkpoint.memory import InMemorySaver

    from nationality_rag.generation.graph import GraphAgent, checkpoint_serde

    class _Embedder:
        def embed_query(self, question):
            return [1.0]

    class _Store:
        def search(self, vector, *, limit):
            return []

    saver = InMemorySaver(serde=checkpoint_serde())
    agent = GraphAgent(_Embedder(), _Store(), None, checkpointer=saver)
    agent.ask("My email is jo@example.com, can I apply?", conversation_id="t")

    saved = list(saver.list({"configurable": {"thread_id": "t"}}))
    assert len(saved) > 1
    for checkpoint in saved:
        assert "jo@example.com" not in repr(checkpoint.checkpoint["channel_values"])
        assert "jo@example.com" not in repr(checkpoint.pending_writes)
