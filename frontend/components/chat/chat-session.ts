// The chat session reducer: a pure state machine over the messages of one
// chat session. Stream events from the API and local events from the hook
// both go through `applyChatEvent`, so the whole send/stream/finish path can
// be exercised with an array of events and no React.

import type { AnswerPart, ChatMessagePublic, ChatStreamEvent, ModelLabel, ProviderLocation } from "@/lib/api";

export type ChatStatus = "idle" | "loading" | "streaming" | "error";

export interface ChatSessionState {
  messages: ChatMessagePublic[];
  /** Id of the answer still arriving; null when no answer is streaming. */
  streamingId: string | null;
  status: ChatStatus;
  /** Set exactly when `status` is "error". */
  error: string | null;
  /**
   * Where the question went, from the model label an error carried when no partial answer was left to show it under:
   * no model wrote anything, so none is named. Null otherwise.
   */
  errorLocation: ProviderLocation | null;
}

export type LocalChatEvent =
  /** The user sent `content`. `id` and `at` come from the caller so the reducer stays deterministic. */
  | { type: "submit"; content: string; id: string; at: string }
  /** Another session's messages are being fetched. */
  | { type: "load" }
  | { type: "loaded"; messages: ChatMessagePublic[] }
  /** The load or the stream failed outside the protocol (transport, HTTP). */
  | { type: "failed"; error: string }
  | { type: "reset" };

export type ChatEvent = ChatStreamEvent | LocalChatEvent;

export const initialChatState: ChatSessionState = {
  messages: [],
  streamingId: null,
  status: "idle",
  error: null,
  errorLocation: null,
};

/** Whether a send would be refused right now: a load or an answer is in progress. */
export function isBusy(status: ChatStatus): boolean {
  return status === "loading" || status === "streaming";
}

/** The temporary id of the answer to the user message `userMessageId`, until `done` names the real one. */
export function answerIdFor(userMessageId: string): string {
  return `${userMessageId}-answer`;
}

export function applyChatEvent(state: ChatSessionState, event: ChatEvent): ChatSessionState {
  switch (event.type) {
    case "submit": {
      const content = event.content.trim();
      if (!content || isBusy(state.status)) return state;
      const base = { session_id: "", sources: null, parts: null, grounded: null, model: null, created_at: event.at, updated_at: event.at };
      const user: ChatMessagePublic = { ...base, id: event.id, role: "user", content };
      const answer: ChatMessagePublic = { ...base, id: answerIdFor(event.id), role: "assistant", content: "" };
      return { messages: [...state.messages, user, answer], streamingId: answer.id, status: "streaming", error: null, errorLocation: null };
    }
    case "sentence":
      return patchAnswer(state, (answer) => {
        const part = { kind: "verified", text: event.content, quote_numbers: event.quote_numbers, quotes: event.quotes } as const;
        return withPart(answer, part);
      });
    case "removed":
    case "unchecked":
      return patchAnswer(state, (answer) => withPart(answer, { kind: event.type, quotes: event.quotes }));
    case "not_found":
      return patchAnswer(state, (answer) => ({ ...answer, content: event.content }));
    case "done": {
      if (!state.streamingId) return state;
      const named = patchAnswer(state, (answer) => ({
        ...answer,
        id: event.message_id ?? answer.id,
        grounded: event.grounded ?? null,
        model: event.model ?? null,
      }));
      return { ...named, streamingId: null, status: "idle" };
    }
    case "error":
      return fail(state, event.content || "An error occurred", event.model ?? null);
    case "failed":
      return fail(state, event.error);
    case "load":
      return { ...initialChatState, status: "loading" };
    case "loaded":
      return { ...initialChatState, messages: event.messages };
    case "reset":
      return initialChatState;
    default:
      return state;
  }
}

/**
 * Ends streaming with an error. A partial answer stays, with the model label the error carried; an answer with no tokens
 * yet is dropped, and where the question went is kept with the error.
 */
function fail(state: ChatSessionState, error: string, model: ModelLabel | null = null): ChatSessionState {
  const answer = state.messages.find((m) => m.id === state.streamingId);
  const partial = answer !== undefined && (answer.content !== "" || (answer.parts?.length ?? 0) > 0);
  const messages = state.messages
    .filter((m) => m !== answer || partial)
    .map((m) => (m === answer && model ? { ...m, model } : m));
  return { messages, streamingId: null, status: "error", error, errorLocation: partial ? null : (model?.location ?? null) };
}

/** `answer` with `part` after its parts; its content stays its verified sentences joined. */
function withPart(answer: ChatMessagePublic, part: AnswerPart): ChatMessagePublic {
  const parts = [...(answer.parts ?? []), part];
  const content = parts.flatMap((p) => (p.kind === "verified" ? [p.text] : [])).join(" ");
  return { ...answer, parts, content };
}

/** Applies `patch` to the streaming answer; a no-op when nothing is streaming. */
function patchAnswer(
  state: ChatSessionState,
  patch: (answer: ChatMessagePublic) => ChatMessagePublic
): ChatSessionState {
  if (!state.streamingId) return state;
  return {
    ...state,
    messages: state.messages.map((m) => (m.id === state.streamingId ? patch(m) : m)),
  };
}
