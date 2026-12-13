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
