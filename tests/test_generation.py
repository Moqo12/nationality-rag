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
