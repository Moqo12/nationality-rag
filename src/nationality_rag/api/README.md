# api

The HTTP API. It decides whether a question may be asked, passes it to the agent, and streams
the answer back.

## How it works

Solid arrows are calls and dashed arrows are replies. This is `POST /api/chat/stream`, the route the page uses.

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as app.py
    participant U as auth.py
    participant L as limits.py
    participant P as Postgres store
    participant G as Agent
    B->>A: POST /api/chat/stream
    opt A sign-in token was sent
        A->>U: user_id(token)
        U-->>A: user id, or error 401
    end
    A->>L: allow(visitor)
    L-->>A: yes, or error 429
    A->>P: claim(conversation)
    P-->>A: allowed, or error 404
    opt At most once an hour
        A->>P: delete_expired()
    end
    A->>G: stream(question)
    loop While the answer is written
        G-->>A: text so far
        A-->>B: text line
    end
    G-->>A: final Answer
    opt Signed in
        A->>P: record_turn()
    end
    A-->>B: done line with sources
```

## Files

| File | What it does |
|---|---|
| `app.py` | The routes: chat, ratings, conversation history and account deletion |
| `auth.py` | Checks Supabase sign-in tokens and deletes accounts |
| `limits.py` | Request limits, per visitor and for the whole day |

## Good to know

- The agent and the Postgres store are built by [`wiring.py`](../wiring.py) on first use, so the
  server starts even when a key is missing.
- Without a database, the Postgres steps are skipped and conversations are kept in memory.
- Error details go to the server log only, because they can include internal addresses.
- Request limits are kept in memory, so they reset when the server restarts.

[Back to the main README](../../../README.md)
