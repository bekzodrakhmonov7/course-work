import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { ChatMessagePublic, ChatSessionPublic, ChatStreamEvent } from "@/lib/api";
import { ChatSessionsProvider, useChatSessions } from "@/components/shell";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { useChatSession } from "./use-chat-session";

const HUB = "hub-1";

function session(overrides: Partial<ChatSessionPublic>): ChatSessionPublic {
  return { id: "s", user_id: "u", hub_id: HUB, title: "Untitled", created_at: "", updated_at: "", ...overrides };
}

function message(overrides: Partial<ChatMessagePublic>): ChatMessagePublic {
  return {
    id: "m",
    session_id: "s",
    role: "user",
    content: "",
    sources: null,
    parts: null,
    grounded: null,
    model: null,
    created_at: "",
    updated_at: "",
    ...overrides,
  };
}

const ANSWER: ChatStreamEvent[] = [
  { type: "sentence", content: "A hub", quote_numbers: [1], quotes: [] },
  { type: "sentence", content: "is a space.", quote_numbers: [1], quotes: [] },
  { type: "done", message_id: "msg-9" },
];

function Probe({
  sessionId,
  onSessionCreated,
}: {
  sessionId: string | null;
  onSessionCreated?: (s: ChatSessionPublic) => void;
}) {
  const chat = useChatSession(sessionId, HUB, { onSessionCreated });
  const { sessions, status: sidebarStatus } = useChatSessions();
  return (
    <div>
      <span data-testid="status">{chat.status}</span>
      <span data-testid="session">{chat.sessionId ?? "none"}</span>
      <span data-testid="error">{chat.error ?? ""}</span>
      <span data-testid="messages">{chat.messages.map((m) => `${m.role}: ${m.content}`).join(" | ")}</span>
      <span data-testid="sidebar">{sessions.map((s) => s.title).join(",")}</span>
      <span data-testid="sidebar-status">{sidebarStatus}</span>
      <button onClick={() => void chat.send("What is a hub?")}>send</button>
    </div>
  );
}

const wrapped = (props: Parameters<typeof Probe>[0]) => (
  <ChatSessionsProvider hubId={HUB}>
    <Probe {...props} />
  </ChatSessionsProvider>
);

function renderProbe(api: ReturnType<typeof signedInFakeApi>["api"], props: Parameters<typeof Probe>[0]) {
  const result = renderWithApi(wrapped(props), api);
  return { ...result, switchTo: (sessionId: string) => result.rerenderWithApi(wrapped({ sessionId })) };
}

/** The fake client reaches `useApi()` only after the auth provider restores the signed-in state. */
async function apiReady() {
  await waitFor(() => expect(screen.getByTestId("sidebar-status").textContent).toBe("ready"));
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("useChatSession", () => {
  it("first send creates the session, tells the sidebar, and streams the answer", async () => {
    const { api } = signedInFakeApi({ chatReplies: ANSWER });
    const onSessionCreated = vi.fn();
    renderProbe(api, { sessionId: null, onSessionCreated });
    await apiReady();
    expect(screen.getByTestId("messages").textContent).toBe("");

    fireEvent.click(screen.getByText("send"));

    await waitFor(() =>
      expect(screen.getByTestId("messages").textContent).toBe("user: What is a hub? | assistant: A hub is a space.")
    );
    expect(screen.getByTestId("status").textContent).toBe("idle");
    expect(onSessionCreated).toHaveBeenCalledTimes(1);
    const created = onSessionCreated.mock.calls[0][0] as ChatSessionPublic;
    expect(created).toMatchObject({ hub_id: HUB, title: "What is a hub?" });
    expect(screen.getByTestId("session").textContent).toBe(created.id);
    expect(screen.getByTestId("sidebar").textContent).toBe("What is a hub?");
    expect(api.state.messages.map((m) => m.content)).toEqual(["What is a hub?"]);
  });

  it("loads an existing session's messages and reloads when the session switches", async () => {
    const { api } = signedInFakeApi({
      sessions: [session({ id: "s1", title: "One" }), session({ id: "s2", title: "Two" })],
      messages: [
        message({ id: "m1", session_id: "s1", content: "First question" }),
        message({ id: "m2", session_id: "s1", role: "assistant", content: "First answer" }),
        message({ id: "m3", session_id: "s2", content: "Other question" }),
      ],
    });
    const { switchTo } = renderProbe(api, { sessionId: "s1" });
    await waitFor(() =>
      expect(screen.getByTestId("messages").textContent).toBe("user: First question | assistant: First answer")
    );
    expect(screen.getByTestId("session").textContent).toBe("s1");

    switchTo("s2");
    await waitFor(() => expect(screen.getByTestId("messages").textContent).toBe("user: Other question"));
    expect(screen.getByTestId("session").textContent).toBe("s2");
    expect(screen.getByTestId("status").textContent).toBe("idle");
  });

  it("a stream error keeps the user's message and reports the error", async () => {
    const { api } = signedInFakeApi({
      sessions: [session({ id: "s1" })],
      chatReplies: [{ type: "error", content: "The AI provider returned an error." }],
    });
    renderProbe(api, { sessionId: "s1" });
    await apiReady();
    fireEvent.click(screen.getByText("send"));
    await waitFor(() => expect(screen.getByTestId("status").textContent).toBe("error"));
    expect(screen.getByTestId("error").textContent).toBe("The AI provider returned an error.");
    expect(screen.getByTestId("messages").textContent).toBe("user: What is a hub?");
  });

  it("a session that cannot be loaded reports the error", async () => {
    const { api } = signedInFakeApi();
    renderProbe(api, { sessionId: "missing" });
    await waitFor(() => expect(screen.getByTestId("status").textContent).toBe("error"));
    expect(screen.getByTestId("error").textContent).toBe("Chat session not found");
  });

  it("switching sessions mid-answer aborts the stream silently and drops the partial answer", async () => {
    const { api } = signedInFakeApi({
      sessions: [session({ id: "s1" }), session({ id: "s2" })],
      messages: [message({ id: "m3", session_id: "s2", content: "Other question" })],
    });
    // The fake yields its replies at once; this stream stalls after one sentence until the test releases it.
    let release!: () => void;
    const stalled = new Promise<void>((resolve) => (release = resolve));
    let signal: AbortSignal | undefined;
    api.chat.sendMessage = (_sessionId, _payload, options) => ({
      async *[Symbol.asyncIterator]() {
        signal = options?.signal;
        yield { type: "sentence", content: "Partial", quote_numbers: [1], quotes: [] };
        await stalled;
        yield { type: "sentence", content: "late", quote_numbers: [1], quotes: [] };
        yield { type: "done" };
      },
    });
    const { switchTo } = renderProbe(api, { sessionId: "s1" });
    await apiReady();
    fireEvent.click(screen.getByText("send"));
    await waitFor(() =>
      expect(screen.getByTestId("messages").textContent).toBe("user: What is a hub? | assistant: Partial")
    );

    switchTo("s2");
    await waitFor(() => expect(screen.getByTestId("messages").textContent).toBe("user: Other question"));
    expect(signal?.aborted).toBe(true);

    release();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.getByTestId("messages").textContent).toBe("user: Other question");
    expect(screen.getByTestId("status").textContent).toBe("idle");
    expect(screen.getByTestId("error").textContent).toBe("");
  });
});
