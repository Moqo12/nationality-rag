import {
  fromThreadMessageLike,
  useAui,
  type ChatModelAdapter,
  type ChatModelRunResult,
  type ExportedMessageRepository,
  type FeedbackAdapter,
  type RemoteThreadListAdapter,
  type ThreadHistoryAdapter,
  type ThreadMessage,
} from "@assistant-ui/react";
import { createAssistantStream } from "assistant-stream";
import { useEffect, useMemo, useRef } from "react";
import {
  conversations,
  sendFeedback,
  streamAnswer,
  type ChatResponse,
  type Conversation,
  type Source,
  type Turn,
} from "./api";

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
 * Connects assistant-ui to our API for visitors who aren't signed in. The server keeps each
 * conversation's history, keyed by a conversation id that is saved on every answer, so only
 * the latest question is sent and a conversation reopened from the sidebar continues where
 * it stopped. Each yield replaces the message content, so the answer grows as it streams in.
 */
export const chatAdapter: ChatModelAdapter = {
  async *run({ messages, abortSignal }) {
    const previous = [...messages].reverse().find((m) => answerMeta(m));
    const conversationId = answerMeta(previous)?.conversationId ?? null;
    yield* answer(textOf(messages[messages.length - 1]), conversationId, abortSignal);
  },
};

/**
 * The same for signed-in users, whose conversations are created on the server when the
 * sidebar starts a thread, so the thread's id is the conversation id.
 */
export const accountChatAdapter: ChatModelAdapter = {
  async *run({ messages, abortSignal, unstable_threadId }) {
    if (!unstable_threadId) throw new Error("Could not start the conversation. Please try again.");
    yield* answer(textOf(messages[messages.length - 1]), unstable_threadId, abortSignal);
  },
};

async function* answer(
  question: string,
  conversationId: string | null,
  abortSignal: AbortSignal,
): AsyncGenerator<ChatModelRunResult> {
  for await (const event of streamAnswer(question, conversationId, abortSignal)) {
    if (event.type === "text") {
      yield { content: [{ type: "text", text: event.text }] };
    } else {
      yield finalResult(event);
    }
  }
}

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

// Signed-in users: the sidebar and each conversation's messages come from the server.

function metadataOf(conversation: Conversation) {
  return {
    status: "regular" as const,
    remoteId: conversation.id,
    title: conversation.title ?? undefined,
    lastMessageAt: new Date(conversation.last_active),
  };
}

/** Rebuilds a conversation's messages from its saved questions and answers. */
export function messagesFromTurns(conversationId: string, turns: Turn[]): ExportedMessageRepository {
  const messages: ExportedMessageRepository["messages"] = [];
  let parentId: string | null = null;
  turns.forEach((turn, i) => {
    const question = fromThreadMessageLike(
      { id: `${conversationId}-q${i}`, role: "user", content: turn.question },
      `${conversationId}-q${i}`,
      { type: "complete", reason: "unknown" },
    );
    const { content, metadata } = finalResult(turn.response);
    const reply = fromThreadMessageLike(
      { id: `${conversationId}-a${i}`, role: "assistant", content: content ?? [], metadata },
      `${conversationId}-a${i}`,
      { type: "complete", reason: "stop" },
    );
    messages.push({ parentId, message: question }, { parentId: question.id, message: reply });
    parentId = reply.id;
  });
  return { headId: parentId, messages };
}

/**
 * Loads a conversation's messages when it is opened. Nothing is written from here: the
 * server saves each answer itself, with personal details removed.
 */
function useAccountThreadAdapters() {
  const aui = useAui();
  const auiRef = useRef(aui);
  useEffect(() => {
    auiRef.current = aui;
  });
  return useMemo(() => {
    const history: ThreadHistoryAdapter = {
      async load() {
        const remoteId = auiRef.current.threadListItem.getState().remoteId;
        if (!remoteId) return { messages: [] };
        return messagesFromTurns(remoteId, await conversations.turns(remoteId));
      },
      async append() {},
    };
    return { history };
  }, []);
}

export function accountThreadListAdapter(userId: string): RemoteThreadListAdapter {
  return {
    storeKey: `account:${userId}`,
    unstable_useAdapters: useAccountThreadAdapters,
    async list() {
      return { threads: (await conversations.list()).map(metadataOf) };
    },
    async initialize() {
      return { remoteId: (await conversations.create()).id };
    },
    async fetch(threadId) {
      return metadataOf(await conversations.get(threadId));
    },
    async rename(remoteId, title) {
      await conversations.rename(remoteId, title);
    },
    async archive() {
      throw new Error("Archiving isn't supported.");
    },
    async delete(remoteId) {
      await conversations.remove(remoteId);
    },
    async generateTitle(remoteId) {
      // The server names a conversation after its first question, once it is answered.
      const { title } = await conversations.get(remoteId);
      return createAssistantStream((controller) => {
        if (title) controller.appendText(title);
      });
    },
  };
}
