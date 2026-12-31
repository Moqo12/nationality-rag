# core

The interfaces and data types the other folders share. Nothing here runs on its own, so the
diagram shows connections, not steps.

## How it works

The code on the left only knows the interface in the middle, never the class on the right.

```mermaid
flowchart LR
    steps["generation/steps.py"]
    pipeline["indexing/pipeline.py"]
    graphpy["generation/graph.py"]
    gemini["providers/gemini.py"]
    subgraph core["core"]
        Embedder["Embedder<br/>text to vectors"]
        LLM["LLM<br/>writes text"]
        VectorStore["VectorStore<br/>stores and searches"]
        Tracer["Tracer<br/>records each step"]
    end
    steps -->|calls| Embedder
    steps -->|calls| LLM
    steps -->|calls| VectorStore
    pipeline -->|calls| Embedder
    pipeline -->|calls| VectorStore
    graphpy -->|calls| Tracer
    gemini -->|calls| Tracer
    Embedder -.->|provided by| GeminiEmbedder
    LLM -.->|provided by| GeminiLLM
    VectorStore -.->|provided by| QdrantStore
    Tracer -.->|provided by| LangfuseTracer["LangfuseTracer<br/>or NO_TRACING"]
```

## Files

| File | What it does |
|---|---|
| `domain.py` | The data passed around: `Chunk`, `Hit`, `Source` and `Answer` |
| `ports.py` | The `Embedder`, `LLM` and `VectorStore` interfaces |
| `tracing.py` | The `Tracer` and `Span` interfaces, and `NO_TRACING`, which records nothing |

## Good to know

- To swap a model or database, write a class with the same methods in
  [`providers`](../providers/README.md) and choose it in [`wiring.py`](../wiring.py).
- The Postgres store has no interface here. `wiring.py` hands it straight to the API.

[Back to the main README](../../../README.md)
