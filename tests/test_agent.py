from nationality_rag.agent.graph import GraphAgent
from nationality_rag.domain import Chunk, Hit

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
