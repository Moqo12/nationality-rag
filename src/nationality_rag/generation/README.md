# generation

Turns a question into a cited answer. `graph.py` decides the order, `steps.py` does each step and
`guards.py` checks the input.

## How it works

Solid arrows are calls and dashed arrows are replies.

```mermaid
sequenceDiagram
    participant A as api
    participant G as graph.py
    participant U as guards.py
    participant S as steps.py
    participant L as Gemini
    participant Q as Qdrant
    A->>G: stream(question)
    G->>U: redact_personal_details()
    U-->>G: clean question
    G->>S: is_small_talk()
    break It is a greeting
        G->>S: introduce()
        G-->>A: introduction
    end
    opt It is a follow-up
        G->>S: standalone_question()
        S->>L: generate()
        L-->>S: full question
        S-->>G: full question
    end
    G->>S: retrieve()
    S->>L: embed_query()
    L-->>S: vector
    S->>Q: search(), 6 closest
    Q-->>S: hits with scores
    S->>S: keep scores of 0.60 or more
    S-->>G: relevant hits
    alt No relevant hits
        G->>S: refuse()
        S-->>G: refusal
    else Some relevant hits
        G->>S: generate()
        S->>L: stream()
        L-->>S: text, piece by piece
        S-->>G: text so far
        G-->>A: text so far
        S->>S: check citations, refuse if none
        S-->>G: Answer
    end
    opt Unless it was a plain refusal
        G->>U: is_about_own_case()
        U-->>G: yes or no
    end
    G-->>A: Answer with any notices
```

## Files

| File | What it does |
|---|---|
| `graph.py` | Runs the steps in order with LangGraph, and is the only file that imports it |
| `steps.py` | What each step does, in plain Python, including the prompts |
| `guards.py` | Removes personal details and spots questions about someone's own case |

## Good to know

- Personal details are removed before the graph starts, because LangGraph saves its input before
  any step runs.
- The 0.60 cut-off is `min_relevance` in [`config.py`](../config.py).
- An answer with no valid citation can't be checked, so it is replaced with a refusal.
- Gemini and Qdrant are reached through the interfaces in [`core`](../core/README.md).

[Back to the main README](../../../README.md)
