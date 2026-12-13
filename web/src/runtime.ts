import type { ChatModelAdapter } from "@assistant-ui/react";
import { ask } from "./api";

/**
 * Connects assistant-ui to our API. The server keeps the conversation history, keyed by
 * conversation_id, so only the latest question is sent.
 */
export function createChatAdapter(conversation: { id: string | null }): ChatModelAdapter {
  return {
    async run({ messages, abortSignal }) {
      const last = messages[messages.length - 1];
      const question = (last?.content ?? [])
        .map((part) => (part.type === "text" ? part.text : ""))
        .join("")
        .trim();
      const reply = await ask(question, conversation.id, abortSignal);
      conversation.id = reply.conversation_id;
      const readAs = reply.read_as ? `*Read as: ${reply.read_as}*\n\n` : "";
      return {
        content: [
          { type: "text", text: readAs + reply.answer },
          ...reply.sources.map((source) => ({
            type: "source" as const,
            sourceType: "url" as const,
            id: `${reply.conversation_id}-${source.number}`,
            url: source.url,
            title: `[${source.number}] ${source.title}${source.section ? ` - ${source.section}` : ""}`,
          })),
        ],
      };
    },
  };
}
