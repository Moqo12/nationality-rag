import type {
  ChatModelAdapter,
  ChatModelRunResult,
  FeedbackAdapter,
  ThreadMessage,
} from "@assistant-ui/react";
import { sendFeedback, streamAnswer, type ChatResponse, type Source } from "./api";

/** Stored on each assistant message, so it survives reloads with the browser's history. */
export type AnswerMeta = { conversationId: string; sources: Source[] };

export function answerMeta(message: ThreadMessage | undefined): AnswerMeta | undefined {
  const custom = message?.metadata?.custom as Partial<AnswerMeta> | undefined;
  return custom?.conversationId ? (custom as AnswerMeta) : undefined;
}

function textOf(message: ThreadMessage | undefined): string {
  return (message?.content ?? [])
    .map((part) => (part.type === "text" ? part.text : ""))
    .join("")
    .trim();
}

/**
 * Connects assistant-ui to our API. The server keeps each conversation's history, keyed by
 * a conversation id that is saved on every answer, so only the latest question is sent and
 * a conversation reopened from the sidebar continues where it stopped. Each yield replaces
 * the message content, so the answer grows as it streams in.
 */
export const chatAdapter: ChatModelAdapter = {
  async *run({ messages, abortSignal }) {
    const question = textOf(messages[messages.length - 1]);
    const previous = [...messages].reverse().find((m) => answerMeta(m));
    const conversationId = answerMeta(previous)?.conversationId ?? null;
    for await (const event of streamAnswer(question, conversationId, abortSignal)) {
      if (event.type === "text") {
        yield { content: [{ type: "text", text: event.text }] };
      } else {
        yield finalResult(event);
      }
    }
  },
};

function finalResult(reply: ChatResponse): ChatModelRunResult {
  const readAs = reply.read_as ? `*Read as: ${reply.read_as}*\n\n` : "";
  const notices = reply.notices.map((notice) => `\n\n> ${notice}`).join("");
  const meta: AnswerMeta = { conversationId: reply.conversation_id, sources: reply.sources };
  return {
    content: [{ type: "text", text: readAs + reply.answer + notices }],
    metadata: { custom: meta },
  };
}

export const feedbackAdapter: FeedbackAdapter = {
  submit({ message, type }) {
    const meta = answerMeta(message);
    if (meta) sendFeedback(meta.conversationId, type, textOf(message)).catch(() => undefined);
  },
};

/** Names a conversation in the sidebar after its first question. */
export const titleFromFirstQuestion = {
  async generateTitle(messages: readonly ThreadMessage[]): Promise<string> {
    const first = textOf(messages.find((m) => m.role === "user"));
    return first.length > 60 ? `${first.slice(0, 57)}…` : first || "New conversation";
  },
};
