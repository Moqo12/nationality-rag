import type { ChatModelAdapter, ChatModelRunResult } from "@assistant-ui/react";
import { streamAnswer, type ChatResponse } from "./api";

/**
 * Connects assistant-ui to our API. The server keeps the conversation history, keyed by
 * conversation_id, so only the latest question is sent. Each yield replaces the message
 * content, so the answer grows as it streams in.
 */
export function createChatAdapter(conversation: { id: string | null }): ChatModelAdapter {
  return {
    async *run({ messages, abortSignal }) {
      const last = messages[messages.length - 1];
      const question = (last?.content ?? [])
        .map((part) => (part.type === "text" ? part.text : ""))
        .join("")
        .trim();
      for await (const event of streamAnswer(question, conversation.id, abortSignal)) {
        if (event.type === "text") {
          yield { content: [{ type: "text", text: event.text }] };
        } else {
          conversation.id = event.conversation_id;
          yield finalContent(event);
        }
      }
    },
  };
}

function notices(reply: ChatResponse): string {
  return reply.notices.map((notice) => `\n\n> ${notice}`).join("");
}

function finalContent(reply: ChatResponse): ChatModelRunResult {
  const readAs = reply.read_as ? `*Read as: ${reply.read_as}*\n\n` : "";
  return {
    content: [
      { type: "text", text: readAs + reply.answer + notices(reply) },
      ...reply.sources.map((source) => ({
        type: "source" as const,
        sourceType: "url" as const,
        id: `${reply.conversation_id}-${source.number}`,
        url: source.url,
        title: `[${source.number}] ${source.title}${source.section ? ` - ${source.section}` : ""}`,
      })),
    ],
  };
}
