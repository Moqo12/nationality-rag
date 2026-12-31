import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from nationality_rag import wiring
from nationality_rag.api.app import create_app
from nationality_rag.core.domain import Chunk, Hit
from nationality_rag.core.tracing import NO_TRACING
from nationality_rag.generation.graph import GraphAgent
from nationality_rag.providers.gemini import GeminiEmbedder, GeminiLLM
from nationality_rag.providers.langfuse import LangfuseTracer, langfuse_client

_HIT = Hit(Chunk("bna-s1", "d", "BNA 1981", "Section 1", "SOURCETEXT", "http://x", None), 0.9)
_LOW = Hit(Chunk("bna-s2", "d", "BNA 1981", "Section 2", "SOURCETEXT", "http://x", None), 0.4)


def _reply(text, tokens):
    usage = SimpleNamespace(
        prompt_token_count=100, candidates_token_count=tokens, thoughts_token_count=5
    )
    return SimpleNamespace(text=text, usage_metadata=usage)


class _Models:
    """Stands in for the Gemini client's `models`."""

    error = None

    def embed_content(self, **_):
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0])])

    def generate_content(self, **_):
        return _reply("REWRITTEN question?", 3)

    def generate_content_stream(self, **_):
        yield _reply("ANSWERTEXT ", 1)
        if self.error:
            raise self.error
        yield _reply("yes [1].", 7)


class _Store:
    def search(self, vector, *, limit):
        return [_HIT, _LOW]


@pytest.fixture
def traced(request):
    """Builds an agent traced by the real Langfuse SDK, with its spans kept in memory."""
    clients = []

    def build(*, capture_text=False, error=None):
        exporter = InMemorySpanExporter()
        client = langfuse_client(
            f"pk-{request.node.name}",  # the SDK shares state between clients with one key
            "sk-test",
            "http://localhost:9",
            "test",
            span_exporter=exporter,
            tracer_provider=TracerProvider(),
        )
        clients.append(client)
        tracer = LangfuseTracer(client, capture_text=capture_text)
        models = _Models()
        models.error = error
        gemini = SimpleNamespace(models=models)
        agent = GraphAgent(
            GeminiEmbedder(gemini, "embed-model", 1, tracer),
            _Store(),
            GeminiLLM(gemini, "chat-model", tracer),
            min_relevance=0.6,
            tracer=tracer,
        )

        def spans():
            client.flush()
            return exporter.get_finished_spans()

        return agent, spans

    yield build
    for client in clients:
        client.shutdown()


def _tree(spans):
    names = {s.context.span_id: s.name for s in spans}
    return sorted((s.name, names.get(s.parent.span_id) if s.parent else None) for s in spans)


def _everything_sent(spans):
    return json.dumps(
        [[s.name, dict(s.attributes), [dict(e.attributes) for e in s.events]] for s in spans]
        + [s.status.description for s in spans],
        default=str,
    )


def test_a_question_through_the_web_api_is_one_trace_in_the_conversations_session(traced):
    agent, spans = traced()
    client = TestClient(create_app(lambda _store: agent, lambda: None, lambda: None))
    for question in ("QUESTIONTEXT?", "FOLLOWUP?"):
        body = {"question": question, "conversation_id": "thread-1"}
        assert '"done"' in client.post("/api/chat/stream", json=body).text

    traces = {}
    for span in spans():
        traces.setdefault(span.context.trace_id, []).append(span)
    first, second = traces.values()
    question = [
        ("embed question", "retrieve"),
        ("gemini", "write answer"),
        ("question", None),
        ("retrieve", "question"),
        ("write answer", "question"),
    ]
    assert _tree(first) == question
    assert _tree(second) == sorted(
        [*question, ("rewrite follow-up", "question"), ("gemini", "rewrite follow-up")]
    )
    assert {s.attributes["session.id"] for s in (*first, *second)} == {"thread-1"}


def test_model_calls_and_search_scores_are_recorded(traced):
    agent, spans = traced()
    agent.ask("Who?")
    by_name = {s.name: s.attributes for s in spans()}
    usage = json.loads(by_name["gemini"]["langfuse.observation.usage_details"])
    assert usage == {"input": 100, "output": 12}  # the last running total, with thinking
    assert by_name["gemini"]["langfuse.observation.model.name"] == "chat-model"
    assert "langfuse.observation.completion_start_time" in by_name["gemini"]
    results = json.loads(by_name["retrieve"]["langfuse.observation.metadata.results"])
    assert results == [{"chunk": "bna-s1", "score": 0.9}, {"chunk": "bna-s2", "score": 0.4}]


_TEXT = ("QUESTIONTEXT", "FOLLOWUP", "REWRITTEN", "ANSWERTEXT", "SOURCETEXT")


@pytest.mark.parametrize("capture_text", [False, True])
def test_text_is_only_sent_when_asked_for(traced, capture_text):
    agent, spans = traced(capture_text=capture_text)
    agent.ask("QUESTIONTEXT jo@example.com?", conversation_id="a")
    agent.ask("FOLLOWUP?", conversation_id="a")
    sent = _everything_sent(spans())
    assert [t in sent for t in _TEXT] == [capture_text] * len(_TEXT)
    assert "jo@example.com" not in sent


def test_failures_are_marked_without_the_exception_message(traced):
    agent, spans = traced(error=RuntimeError("secret-host QUESTIONTEXT"))
    with pytest.raises(RuntimeError):
        agent.ask("Who?")
    finished = spans()
    levels = {s.name: s.attributes.get("langfuse.observation.level") for s in finished}
    assert levels["question"] == levels["write answer"] == levels["gemini"] == "ERROR"
    assert levels["retrieve"] != "ERROR"
    assert "secret-host" not in _everything_sent(finished)


def test_an_abandoned_answer_still_ends_its_trace(traced):
    agent, spans = traced()
    stream = agent.stream("Who?")
    next(stream)
    stream.close()
    [question] = [s for s in spans() if s.name == "question"]
    assert question.attributes["langfuse.observation.level"] == "WARNING"


def test_tracing_is_off_without_both_keys(monkeypatch):
    monkeypatch.setattr(wiring.settings, "langfuse_public_key", "pk")
    monkeypatch.setattr(wiring.settings, "langfuse_secret_key", None)
    assert wiring.build_tracer() is NO_TRACING
