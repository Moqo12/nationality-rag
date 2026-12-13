r"""Wires the steps into a LangGraph graph. This is the only module that imports LangGraph.

    retrieve --(hits)--> generate --> end
             \--(none)--> refuse  --> end
"""

from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from nationality_rag.agent import steps
from nationality_rag.domain import Answer, Hit
from nationality_rag.ports import LLM, Embedder, VectorStore


class _State(TypedDict, total=False):
    question: str
    hits: list[Hit]
    answer: Answer


class GraphAgent:
    def __init__(
        self, embedder: Embedder, store: VectorStore, llm: LLM, *, top_k: int = 6
    ) -> None:
        def retrieve(state: _State) -> _State:
            return {"hits": steps.retrieve(state["question"], embedder, store, limit=top_k)}

        def generate(state: _State) -> _State:
            return {"answer": steps.generate(state["question"], state["hits"], llm)}

        def refuse(state: _State) -> _State:
            return {"answer": steps.refuse()}

        builder = StateGraph(_State)
        builder.add_node("retrieve", retrieve)
        builder.add_node("generate", generate)
        builder.add_node("refuse", refuse)
        builder.add_edge(START, "retrieve")
        builder.add_conditional_edges(
            "retrieve",
            lambda state: "generate" if state["hits"] else "refuse",
            ["generate", "refuse"],
        )
        builder.add_edge("generate", END)
        builder.add_edge("refuse", END)
        self._graph = builder.compile()

    def ask(self, question: str) -> Answer:
        return self._graph.invoke({"question": question})["answer"]
