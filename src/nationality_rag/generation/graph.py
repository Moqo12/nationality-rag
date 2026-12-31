r"""Wires the steps into a LangGraph graph. This is the only module that imports LangGraph.

    start --(greeting)--> introduce --> end
          \--(question)--> rewrite --> retrieve --(relevant hits)--> generate --> end
                                                \--(none)----------> refuse  --> end

Personal details are removed from the question before it enters the graph, because the
checkpointer saves the graph's input before any node runs.

State is checkpointed per conversation (thread_id), so a follow-up can refer to earlier
questions. The checkpoints are held in memory and last as long as the process.
"""

from __future__ import annotations

import operator
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Annotated, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from nationality_rag.core.domain import Answer, Chunk, Hit, Source
from nationality_rag.core.ports import LLM, Embedder, VectorStore
from nationality_rag.core.tracing import NO_TRACING, Kind, Span, Tracer, ending
from nationality_rag.generation import guards, steps

# Our own types stored in checkpoints; LangGraph needs them listed to load them back.
_CHECKPOINT_TYPES = [(t.__module__, t.__name__) for t in (Answer, Chunk, Hit, Source)]


def checkpoint_serde() -> JsonPlusSerializer:
    """The serializer any checkpointer for this graph must use."""
    return JsonPlusSerializer(allowed_msgpack_modules=_CHECKPOINT_TYPES)


class _State(TypedDict, total=False):
    question: str  # with personal details already removed
    redacted: bool  # personal details were removed from the question
    standalone: str  # the same question with references to earlier turns resolved
    hits: list[Hit]
    answer: Answer
    # (standalone question, answer text) pairs; each turn is appended, not overwritten.
    history: Annotated[list[tuple[str, str]], operator.add]


@dataclass(frozen=True)
class _Turn:
    """Passed to each step but, unlike the state, not saved by the checkpointer."""

    span: Span


class GraphAgent:
    def __init__(
        self,
        embedder: Embedder,
        store: VectorStore,
        llm: LLM,
        *,
        top_k: int = 6,
        min_relevance: float = 0.0,
        checkpointer: BaseCheckpointSaver | None = None,
        tracer: Tracer = NO_TRACING,
    ) -> None:
        """checkpointer stores conversations; by default they are kept in memory only."""

        self._tracer = tracer

        @contextmanager
        def step(runtime: Runtime[_Turn], name: str, kind: Kind, text: str) -> Iterator[Span]:
            with tracer.inside(runtime.context.span):
                span = tracer.start(name, kind, input=text)
                with ending(span), tracer.inside(span):
                    yield span

        def rewrite(state: _State, runtime: Runtime[_Turn]) -> _State:
            history = state.get("history", [])
            if not history:
                return {"standalone": state["question"]}
            with step(runtime, "rewrite follow-up", "chain", state["question"]) as span:
                standalone = steps.standalone_question(state["question"], history, llm)
                span.update(output=standalone)
            return {"standalone": standalone}

        def retrieve(state: _State, runtime: Runtime[_Turn]) -> _State:
            with step(runtime, "retrieve", "retriever", state["standalone"]) as span:

                def record(results: list[Hit]) -> None:
                    # Results under the cut-off are kept too, to help choose min_relevance.
                    found = [
                        {"chunk": h.chunk.chunk_id, "score": round(h.score, 3)} for h in results
                    ]
                    span.update(metadata={"results": found, "min_relevance": min_relevance})

                hits = steps.retrieve(
                    state["standalone"],
                    embedder,
                    store,
                    limit=top_k,
                    min_score=min_relevance,
                    on_results=record,
                )
            return {"hits": hits}

        def finish(state: _State, answer: Answer) -> _State:
            notices = []
            if state.get("redacted"):
                notices.append(guards.REDACTION_NOTICE)
            # Answers about the rules, or a decline, can be read as advice; plain refusals can't.
            declined = answer.text == steps.DECLINED
            if (not answer.refused or declined) and guards.is_about_own_case(state["question"]):
                notices.append(guards.ADVISER_NOTICE)
            return {
                "answer": replace(answer, question=state["standalone"], notices=tuple(notices)),
                "history": [(state["standalone"], answer.text)],
            }

        def generate(state: _State, runtime: Runtime[_Turn]) -> _State:
            writer = get_stream_writer()
            with step(runtime, "write answer", "chain", state["standalone"]) as span:
                answer = steps.generate(
                    state["standalone"],
                    state["hits"],
                    llm,
                    on_text=lambda text: writer({"text": text}),
                )
                span.update(output=answer.text)
            return finish(state, answer)

        def refuse(state: _State) -> _State:
            return finish(state, steps.refuse())

        def introduce(state: _State) -> _State:
            # Not added to history, so follow-ups refer to real questions.
            notices = (guards.REDACTION_NOTICE,) if state.get("redacted") else ()
            return {"answer": replace(steps.introduce(), notices=notices)}

        builder = StateGraph(_State, context_schema=_Turn)
        builder.add_node("introduce", introduce)
        builder.add_node("rewrite", rewrite)
        builder.add_node("retrieve", retrieve)
        builder.add_node("generate", generate)
        builder.add_node("refuse", refuse)
        builder.add_conditional_edges(
            START,
            lambda state: "introduce" if steps.is_small_talk(state["question"]) else "rewrite",
            ["introduce", "rewrite"],
        )
        builder.add_edge("introduce", END)
        builder.add_edge("rewrite", "retrieve")
        builder.add_conditional_edges(
            "retrieve",
            lambda state: "generate" if state["hits"] else "refuse",
            ["generate", "refuse"],
        )
        builder.add_edge("generate", END)
        builder.add_edge("refuse", END)
        checkpointer = checkpointer or InMemorySaver(serde=checkpoint_serde())
        self._graph = builder.compile(checkpointer=checkpointer)

    def ask(self, question: str, *, conversation_id: str | None = None) -> Answer:
        """Answer a question. Calls sharing a conversation_id remember each other."""
        *_, answer = self.stream(question, conversation_id=conversation_id)
        return answer

    def stream(
        self, question: str, *, conversation_id: str | None = None
    ) -> Iterator[str | Answer]:
        """Yield the answer text so far as it is written, then the final Answer.

        The final text can differ from the last partial one, e.g. when it is refused for
        having no valid citation.
        """
        conversation_id = conversation_id or str(uuid.uuid4())
        config = {"configurable": {"thread_id": conversation_id}}
        question, redacted = guards.redact_personal_details(question)
        with ending(self._tracer.start_question(question, conversation_id=conversation_id)) as span:
            answer = None
            for mode, chunk in self._graph.stream(
                {"question": question, "redacted": redacted},
                config,
                context=_Turn(span),
                stream_mode=["custom", "updates"],
            ):
                if mode == "custom":
                    yield chunk["text"]
                else:
                    for update in chunk.values():
                        if update and "answer" in update:
                            answer = update["answer"]
            if answer is None:
                raise RuntimeError("the graph finished without an answer")
            span.update(
                output=answer.text,
                metadata={
                    "refused": answer.refused,
                    "cited_chunks": [s.chunk.chunk_id for s in answer.sources],
                    "personal_details_removed": redacted,
                },
            )
        yield answer
