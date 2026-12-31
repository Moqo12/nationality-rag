# web

The React page people use, built on assistant-ui. It reads the server's settings, checks for a
saved sign-in, then streams answers.

## How it works

Solid arrows are calls and dashed arrows are replies.

```mermaid
sequenceDiagram
    participant V as Visitor
    participant M as main.tsx
    participant C as account.ts
    participant R as runtime.ts
    participant A as api.ts
    participant F as FastAPI
    V->>M: open the page
    M->>A: getMeta()
    A->>F: GET /api/meta
    F-->>A: sign-in settings
    A-->>M: settings
    M->>C: saved sign-in?
    C-->>M: signed in or guest
    opt Signed in
        R->>A: list conversations
        A->>F: GET /api/conversations
        F-->>A: conversations
        A-->>R: fill the sidebar
    end
    V->>R: question
    R->>A: streamAnswer()
    A->>C: get access token
    C-->>A: token, or none
    A->>F: POST /api/chat/stream
    loop Each line of the reply
        F-->>A: one JSON line
        A-->>R: text so far, or final
        R-->>V: the answer grows
    end
    R-->>V: sources and rating buttons
```

## Files

| File | What it does |
|---|---|
| `src/main.tsx` | Starts the app and lays out the page |
| `src/account.ts` | Sign-in with Supabase Auth |
| `src/runtime.ts` | Connects assistant-ui to our API |
| `src/api.ts` | Every request to the server |
| `src/components/` | The chat, sidebar, account menu, sources and buttons |
| `public/privacy.html` | The privacy page |

## Good to know

- Signed out, the conversation list is kept in the browser. Signed in, it comes from the server.
- Only the latest question is sent. The server keeps the rest of the conversation.
- `npm run dev` serves the page on port 5173 and passes `/api` to port 8000. `npm run build`
  writes `dist/`, which FastAPI serves.

[Back to the main README](../README.md)
