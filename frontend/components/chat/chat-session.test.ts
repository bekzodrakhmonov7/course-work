import { describe, expect, it } from "vitest";
import type { ChatMessagePublic, Quote } from "@/lib/api";
import { applyChatEvent, initialChatState, type ChatEvent, type ChatSessionState } from "./chat-session";

const AT = "2026-11-09T10:00:00.000Z";
const QUOTE: Quote = {
  chunk_id: "chunk-1",
  page_id: "page-1",
  hub_id: "hub-1",
  chunk_index: 0,
  title: "Hubs",
  content: "A hub is a named space.",
  source_type: "page",
  attachment_id: null,
  number: 1,
  version_id: null,
  version: 2,
  outdated: false,
  gone: null,
};
const HISTORY: ChatMessagePublic = {
  id: "msg-1",
  session_id: "session-1",
  role: "user",
  content: "Earlier question",
  sources: null,
  parts: null,
  grounded: null,
  model: null,
  created_at: AT,
  updated_at: AT,
};
const submit: ChatEvent = { type: "submit", content: "What is a hub?", id: "local-1", at: AT };

/** A `sentence` event naming quote 1, with the quote when it is new. */
function sentence(content: string, quotes: Quote[] = []): ChatEvent {
  return { type: "sentence", content, quote_numbers: [1], quotes };
}

function run(events: ChatEvent[], from: ChatSessionState = initialChatState): ChatSessionState {
  return events.reduce(applyChatEvent, from);
}

describe("applyChatEvent", () => {
  it("submit adds the user's message and an empty answer that is streaming", () => {
    const state = run([submit]);
    expect(state.status).toBe("streaming");
    expect(state.error).toBeNull();
    expect(state.messages.map((m) => [m.role, m.content])).toEqual([
      ["user", "What is a hub?"],
      ["assistant", ""],
    ]);
    expect(state.messages[0].id).toBe("local-1");
    expect(state.messages[0].created_at).toBe(AT);
    expect(state.streamingId).toBe(state.messages[1].id);
  });

  it("each sentence becomes a part of the one streaming answer, in order, with its quotes", () => {
    const state = run([submit, sentence("A hub is a space.", [QUOTE]), sentence("It has pages.")]);
    expect(state.messages).toHaveLength(2);
    expect(state.messages[1].parts).toEqual([
      { kind: "verified", text: "A hub is a space.", quote_numbers: [1], quotes: [QUOTE] },
      { kind: "verified", text: "It has pages.", quote_numbers: [1], quotes: [] },
    ]);
    expect(state.messages[1].content).toBe("A hub is a space. It has pages.");
    expect(state.status).toBe("streaming");
  });

  it("a removed sentence becomes a part holding only its quotes, and adds nothing to the answer's text", () => {
    const state = run([submit, { type: "removed", quotes: [QUOTE] }, sentence("It has pages.")]);
    expect(state.messages[1].parts).toEqual([
      { kind: "removed", quotes: [QUOTE] },
      { kind: "verified", text: "It has pages.", quote_numbers: [1], quotes: [] },
    ]);
    expect(state.messages[1].content).toBe("It has pages.");
  });

  it("a sentence the checking model could not check becomes a part holding only its quotes", () => {
    const state = run([submit, { type: "unchecked", quotes: [QUOTE] }, { type: "unchecked", quotes: [] }]);
    expect(state.messages[1].parts).toEqual([
      { kind: "unchecked", quotes: [QUOTE] },
      { kind: "unchecked", quotes: [] },
    ]);
    expect(state.messages[1].content).toBe("");
  });

  it("a stream error keeps a partial answer whose only parts are removed sentences", () => {
    const state = run([submit, { type: "removed", quotes: [QUOTE] }, { type: "error", content: "Provider failed" }]);
    expect(state.messages.map((m) => m.parts ?? null)).toEqual([null, [{ kind: "removed", quotes: [QUOTE] }]]);
  });

  it("not_found gives the answer the fixed sentence and no parts", () => {
    const sentenceOfNotFound = 'I couldn\'t find an answer to this in the "Hubs" hub.';
    const state = run([submit, { type: "not_found", content: sentenceOfNotFound }, { type: "done", message_id: "m" }]);
    expect([state.messages[1].content, state.messages[1].parts ?? null]).toEqual([sentenceOfNotFound, null]);
  });

  it("done gives the answer its server id and ends streaming", () => {
    const state = run([submit, sentence("Yes.", [QUOTE]), { type: "done", message_id: "msg-42" }]);
    expect(state.streamingId).toBeNull();
    expect(state.status).toBe("idle");
    expect(state.messages[1].id).toBe("msg-42");
    expect(state.messages[1].content).toBe("Yes.");
  });

  it("a stream error keeps the partial answer and reports the error", () => {
    const state = run([submit, sentence("Half an answer.", [QUOTE]), { type: "error", content: "Provider failed" }]);
    expect(state.status).toBe("error");
    expect(state.error).toBe("Provider failed");
    expect(state.streamingId).toBeNull();
    expect(state.messages.map((m) => m.content)).toEqual(["What is a hub?", "Half an answer."]);
  });

  it("an error before any sentence drops the empty answer but keeps the user's message", () => {
    const state = run([submit, { type: "error" }]);
    expect(state.error).toBe("An error occurred");
    expect(state.messages.map((m) => m.role)).toEqual(["user"]);
  });

  const MODEL = { provider: "local", name: "local-answering", location: "cloud" } as const;

  it("a stream error gives the partial answer the model label it carries", () => {
    const state = run([submit, sentence("Half.", [QUOTE]), { type: "error", content: "Provider failed", model: MODEL }]);
    expect([state.messages[1].model, state.errorLocation]).toEqual([MODEL, null]);
  });

  it("a stream error before any sentence keeps where the question went with the error, until the next question", () => {
    const failed = run([submit, { type: "error", content: "Provider failed", model: MODEL }]);
    expect([failed.messages.map((m) => m.role), failed.errorLocation]).toEqual([["user"], "cloud"]);
    const again = applyChatEvent(failed, { type: "submit", content: "Retry", id: "local-2", at: AT });
    expect(again.errorLocation).toBeNull();
  });

  it("ignores a submit while an answer is streaming", () => {
    const streaming = run([submit, sentence("A.", [QUOTE])]);
    const again = applyChatEvent(streaming, { type: "submit", content: "Second", id: "local-2", at: AT });
    expect(again).toBe(streaming);
  });

  it("ignores a blank submit", () => {
    expect(run([{ type: "submit", content: "   ", id: "local-1", at: AT }])).toBe(initialChatState);
  });

  it("a new submit clears the previous error", () => {
    const state = run([submit, { type: "error", content: "boom" }, { type: "submit", content: "Retry", id: "local-2", at: AT }]);
    expect(state.status).toBe("streaming");
    expect(state.error).toBeNull();
    expect(state.messages.map((m) => m.content)).toEqual(["What is a hub?", "Retry", ""]);
  });

  it("load empties the list while another session's messages arrive, loaded fills it", () => {
    const streaming = run([submit, sentence("A.", [QUOTE])]);
    const loading = applyChatEvent(streaming, { type: "load" });
    expect(loading).toEqual({ messages: [], streamingId: null, status: "loading", error: null, errorLocation: null });
    const loaded = applyChatEvent(loading, { type: "loaded", messages: [HISTORY] });
    expect(loaded).toEqual({ messages: [HISTORY], streamingId: null, status: "idle", error: null, errorLocation: null });
  });

  it("ignores a submit while loading", () => {
    const loading = run([{ type: "load" }]);
    expect(applyChatEvent(loading, submit)).toBe(loading);
  });

  it("a failed load reports the error with an empty list", () => {
    const state = run([{ type: "load" }, { type: "failed", error: "Chat session not found" }]);
    expect(state).toEqual({ messages: [], streamingId: null, status: "error", error: "Chat session not found", errorLocation: null });
  });

  it("reset returns to the initial state", () => {
    expect(run([submit, sentence("A.", [QUOTE]), { type: "reset" }])).toEqual(initialChatState);
  });
});
