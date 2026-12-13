from nationality_rag.core.domain import Chunk, Hit
from nationality_rag.generation.graph import GraphAgent

_CHUNK = Chunk("c1", "d1", "BNA 1981", "Section 1", "A person born...", "http://x", "2025")


class _Embedder:
    def embed_query(self, question):
        return [1.0]


class _Store:
    def __init__(self, hits):
        self.hits = hits

    def search(self, vector, *, limit):
        return self.hits


class _LLM:
    def __init__(self, reply):
        self.reply = reply
        self.calls = 0

    def generate(self, *, system, prompt):
        self.calls += 1
        return self.reply

    def stream(self, *, system, prompt):
        reply = self.generate(system=system, prompt=prompt)
        yield from (reply[i : i + 3] for i in range(0, len(reply), 3))


_HITS = (Hit(_CHUNK, 0.9),)


def _ask(reply, hits=_HITS):
    llm = _LLM(reply)
    return GraphAgent(_Embedder(), _Store(list(hits)), llm).ask("q?"), llm


def test_cited_answer_returns_its_sources():
    answer, _ = _ask("Yes, by birth [1].")
    assert not answer.refused
    assert [(s.number, s.chunk) for s in answer.sources] == [(1, _CHUNK)]


def test_no_hits_refuses_without_calling_the_model():
    answer, llm = _ask("unused", hits=())
    assert answer.refused
    assert llm.calls == 0


def test_uncited_or_invalid_citation_is_refused():
    for reply in ("INSUFFICIENT", "Yes, definitely.", "Yes [7]."):
        assert _ask(reply)[0].refused, reply


class _ScriptedLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def generate(self, *, system, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0)

    def stream(self, *, system, prompt):
        reply = self.generate(system=system, prompt=prompt)
        yield from (reply[i : i + 3] for i in range(0, len(reply), 3))


def test_follow_up_is_rewritten_using_the_same_conversation_only(caplog):
    llm = _ScriptedLLM("Spouses can [1].", "Can a spouse naturalise?", "Yes [1].", "Other [1].")
    agent = GraphAgent(_Embedder(), _Store([Hit(_CHUNK, 0.9)]), llm)

    agent.ask("Who is a spouse?", conversation_id="a")
    follow_up = agent.ask("Can one naturalise?", conversation_id="a")
    assert follow_up.question == "Can a spouse naturalise?"
    assert "Who is a spouse?" in llm.prompts[1]  # the rewrite saw the earlier turn

    other = agent.ask("And this?", conversation_id="b")
    assert other.question == "And this?"  # no history, so no rewrite call
    assert not llm.replies
    assert "unregistered type" not in caplog.text


def test_citations_are_renumbered_in_order_of_first_mention():
    hits = [Hit(Chunk(f"c{i}", "d", f"T{i}", None, "x", "http://x", None), 0.5) for i in range(5)]
    llm = _LLM("A [4]. B [2, 4, 9]. C [9].")
    answer = GraphAgent(_Embedder(), _Store(hits), llm).ask("q?")
    assert answer.text == "A [1]. B [2, 1]. C ."
    assert [(s.number, s.chunk.title) for s in answer.sources] == [(1, "T3"), (2, "T1")]


def test_greetings_get_an_introduction_without_a_model_call():
    llm = _LLM("unused")
    agent = GraphAgent(_Embedder(), _Store([Hit(_CHUNK, 0.9)]), llm)
    for question in ("Hi!", "who are you?", "What can you do"):
        answer = agent.ask(question, conversation_id="a")
        assert "UK nationality law" in answer.text and not answer.refused
    assert llm.calls == 0
    assert agent.ask("Who am I?").text != answer.text  # not small talk


def test_stream_yields_growing_text_then_the_answer():
    llm = _LLM("Yes, by birth [1].")
    events = list(GraphAgent(_Embedder(), _Store([Hit(_CHUNK, 0.9)]), llm).stream("q?"))
    partials, final = events[:-1], events[-1]
    assert len(partials) > 1 and all(isinstance(p, str) for p in partials)
    assert partials[-1] == "Yes, by birth [1]."
    assert final.text == "Yes, by birth [1]." and final.sources


def test_no_answer_marker_is_never_streamed():
    events = list(
        GraphAgent(_Embedder(), _Store([Hit(_CHUNK, 0.9)]), _LLM("INSUFFICIENT")).stream("q?")
    )
    assert len(events) == 1 and events[0].refused
