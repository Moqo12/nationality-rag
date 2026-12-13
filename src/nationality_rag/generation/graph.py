r"""Wires the steps into a LangGraph graph. This is the only module that imports LangGraph.

    rewrite --> retrieve --(hits)--> generate --> end
                         \--(none)--> refuse  --> end

State is checkpointed per conversation (thread_id), so a follow-up can refer to earlier
questions. The checkpoints are held in memory and last as long as the process.
"""

from __future__ import annotations

import operator
import uuid
from dataclasses import replace
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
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
            return finish(state, steps.generate(state["standalone"], state["hits"], llm))

        def refuse(state: _State) -> _State:
            return finish(state, steps.refuse())

        builder = StateGraph(_State)
        builder.add_node("rewrite", rewrite)
        builder.add_node("retrieve", retrieve)
        builder.add_node("generate", generate)
        builder.add_node("refuse", refuse)
        builder.add_edge(START, "rewrite")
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
        config = {"configurable": {"thread_id": conversation_id or str(uuid.uuid4())}}
        return self._graph.invoke({"question": question}, config)["answer"]
