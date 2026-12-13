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

export async function ask(
  question: string,
  conversationId: string | null,
  signal?: AbortSignal,
): Promise<ChatResponse> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, conversation_id: conversationId }),
    signal,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : null;
    throw new Error(detail ?? "Could not reach the server. Please try again.");
  }
  return response.json();
}

export async function lastChecked(): Promise<string | null> {
  const response = await fetch("/api/meta");
  return response.ok ? (await response.json()).sources_last_checked : null;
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
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, conversation_id: conversationId }),
    signal,
  });
  if (!response.ok || !response.body) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : null;
    throw new Error(detail ?? "Could not reach the server. Please try again.");
  }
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
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id: conversationId, rating, answer }),
  });
}
