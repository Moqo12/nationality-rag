r"""Wires the steps into a LangGraph graph. This is the only module that imports LangGraph.

    start --(greeting)--> introduce --> end
          \--(question)--> rewrite --> retrieve --(hits)--> generate --> end
                                                \--(none)--> refuse  --> end

State is checkpointed per conversation (thread_id), so a follow-up can refer to earlier
questions. The checkpoints are held in memory and last as long as the process.
"""

from __future__ import annotations

import operator
import uuid
from collections.abc import Iterator
from dataclasses import replace
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from nationality_rag.core.domain import Answer, Chunk, Hit, Source
from nationality_rag.core.ports import LLM, Embedder, VectorStore
from nationality_rag.generation import steps

# Our own types stored in checkpoints; LangGraph needs them listed to load them back.
_CHECKPOINT_TYPES = [(t.__module__, t.__name__) for t in (Answer, Chunk, Hit, Source)]


class _State(TypedDict, total=False):
    question: str  # as the user typed it
    standalone: str  # the same question with references to earlier turns resolved
    hits: list[Hit]
    answer: Answer
    # (standalone question, answer text) pairs; each turn is appended, not overwritten.
    history: Annotated[list[tuple[str, str]], operator.add]


class GraphAgent:
    def __init__(
        self, embedder: Embedder, store: VectorStore, llm: LLM, *, top_k: int = 6
    ) -> None:
        def rewrite(state: _State) -> _State:
            history = state.get("history", [])
            return {"standalone": steps.standalone_question(state["question"], history, llm)}

        def retrieve(state: _State) -> _State:
            return {"hits": steps.retrieve(state["standalone"], embedder, store, limit=top_k)}

        def finish(state: _State, answer: Answer) -> _State:
            return {
                "answer": replace(answer, question=state["standalone"]),
                "history": [(state["standalone"], answer.text)],
            }

        def generate(state: _State) -> _State:
            writer = get_stream_writer()
            answer = steps.generate(
                state["standalone"], state["hits"], llm, on_text=lambda text: writer({"text": text})
            )
            return finish(state, answer)

        def refuse(state: _State) -> _State:
            return finish(state, steps.refuse())

        def introduce(state: _State) -> _State:
            # Not added to history, so follow-ups refer to real questions.
            return {"answer": steps.introduce()}

        builder = StateGraph(_State)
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
        serde = JsonPlusSerializer(allowed_msgpack_modules=_CHECKPOINT_TYPES)
        self._graph = builder.compile(checkpointer=InMemorySaver(serde=serde))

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
        config = {"configurable": {"thread_id": conversation_id or str(uuid.uuid4())}}
        answer = None
        for mode, chunk in self._graph.stream(
            {"question": question}, config, stream_mode=["custom", "updates"]
        ):
            if mode == "custom":
                yield chunk["text"]
            else:
                for update in chunk.values():
                    if update and "answer" in update:
                        answer = update["answer"]
        if answer is None:
            raise RuntimeError("the graph finished without an answer")
        yield answer
