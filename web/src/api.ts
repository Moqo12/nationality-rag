export type Source = {
  number: number;
  title: string;
  section: string | null;
  url: string;
  version: string | null;
  text: string;
};

export type ChatResponse = {
  conversation_id: string;
  answer: string;
  read_as: string | null;
  refused: boolean;
  sources: Source[];
  notices: string[];
};

/** Supabase Auth settings, or null when the server doesn't offer sign-in. */
export type AuthConfig = { url: string; publishable_key: string } | null;

export type Meta = { sources_last_checked: string | null; auth: AuthConfig };

export type Conversation = { id: string; title: string | null; last_active: string };

export type Turn = { question: string; response: ChatResponse };

// The signed-in user's access token, or null while signed out. Set by the account code.
let accessToken: () => Promise<string | null> = async () => null;

export function setAccessTokenSource(source: () => Promise<string | null>): void {
  accessToken = source;
}

async function headers(): Promise<Record<string, string>> {
  const token = await accessToken();
  return {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

async function errorFrom(response: Response): Promise<Error> {
  const body = await response.json().catch(() => null);
  const detail = typeof body?.detail === "string" ? body.detail : null;
  return new Error(detail ?? "Could not reach the server. Please try again.");
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: await headers(),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw await errorFrom(response);
  return response.json();
}

export async function getMeta(): Promise<Meta> {
  const response = await fetch("/api/meta");
  if (!response.ok) throw await errorFrom(response);
  const meta = await response.json();
  return { sources_last_checked: meta.sources_last_checked ?? null, auth: meta.auth ?? null };
}

export type StreamEvent = { type: "text"; text: string } | ({ type: "done" } & ChatResponse);

/** Reads the newline-delimited JSON stream from /api/chat/stream. */
export async function* streamAnswer(
  question: string,
  conversationId: string | null,
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent> {
  const response = await fetch("/api/chat/stream", {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ question, conversation_id: conversationId }),
    signal,
  });
  if (!response.ok || !response.body) throw await errorFrom(response);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      if (!line.trim()) continue;
      const event = JSON.parse(line);
      if (event.type === "error") throw new Error(event.detail);
      yield event as StreamEvent;
    }
  }
}

export async function sendFeedback(
  conversationId: string,
  rating: "positive" | "negative",
  answer: string,
): Promise<void> {
  await fetch("/api/feedback", {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ conversation_id: conversationId, rating, answer }),
  });
}

// Conversation history of the signed-in user.

export const conversations = {
  list: () =>
    request<{ conversations: Conversation[] }>("GET", "/api/conversations").then(
      (body) => body.conversations,
    ),
  create: () => request<Conversation>("POST", "/api/conversations"),
  get: (id: string) => request<Conversation>("GET", `/api/conversations/${encodeURIComponent(id)}`),
  turns: (id: string) =>
    request<{ turns: Turn[] }>("GET", `/api/conversations/${encodeURIComponent(id)}/turns`).then(
      (body) => body.turns,
    ),
  rename: (id: string, title: string) =>
    request("PATCH", `/api/conversations/${encodeURIComponent(id)}`, { title }),
  remove: (id: string) => request("DELETE", `/api/conversations/${encodeURIComponent(id)}`),
};

export async function deleteAccount(): Promise<void> {
  await request("DELETE", "/api/account");
}
