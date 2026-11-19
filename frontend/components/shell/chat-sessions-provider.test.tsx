import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { ChatSessionPublic } from "@/lib/api";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { ChatSessionsProvider, useChatSessions } from "./chat-sessions-provider";

function session(overrides: Partial<ChatSessionPublic>): ChatSessionPublic {
  return {
    id: "s",
    user_id: "u",
    hub_id: "hub-1",
    title: "Untitled",
    created_at: "",
    updated_at: "",
    ...overrides,
  };
}

function Probe() {
  const { sessions, status, add, remove, rename } = useChatSessions();
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="sessions">{sessions.map((s) => s.title).join(",")}</span>
      <button onClick={() => add(session({ id: "new", title: "New" }))}>add</button>
      <button onClick={() => void remove(sessions[0].id)}>remove-first</button>
      <button onClick={() => void rename(sessions[sessions.length - 1].id, "Renamed")}>rename-last</button>
    </div>
  );
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const seeded = [
  session({ id: "h1", hub_id: "hub-1", title: "Hub one" }),
  session({ id: "h2", hub_id: "hub-2", title: "Hub two" }),
];

describe("ChatSessionsProvider", () => {
  it("lists only the active hub's sessions", async () => {
    const { api } = signedInFakeApi({ sessions: seeded });
    renderWithApi(
      <ChatSessionsProvider hubId="hub-1">
        <Probe />
      </ChatSessionsProvider>,
      api
    );
    await screen.findByText("ready");
    expect(screen.getByTestId("sessions").textContent).toBe("Hub one");
  });

  it("reloads when the hub changes", async () => {
    const { api } = signedInFakeApi({ sessions: seeded });
    const { rerenderWithApi } = renderWithApi(
      <ChatSessionsProvider hubId="hub-1">
        <Probe />
      </ChatSessionsProvider>,
      api
    );
    await screen.findByText("ready");
    rerenderWithApi(
      <ChatSessionsProvider hubId="hub-2">
        <Probe />
      </ChatSessionsProvider>
    );
    await waitFor(() => expect(screen.getByTestId("sessions").textContent).toBe("Hub two"));
  });

  it("has no sessions outside a hub, and asks the server for none", async () => {
    const { api } = signedInFakeApi({ sessions: seeded });
    const listSessions = vi.spyOn(api.chat, "listSessions");
    const { rerenderWithApi } = renderWithApi(
      <ChatSessionsProvider hubId="hub-1">
        <Probe />
      </ChatSessionsProvider>,
      api
    );
    await waitFor(() => expect(screen.getByTestId("sessions").textContent).toBe("Hub one"));
    rerenderWithApi(
      <ChatSessionsProvider hubId={null}>
        <Probe />
      </ChatSessionsProvider>
    );
    await waitFor(() => expect(screen.getByTestId("sessions").textContent).toBe(""));
    expect(screen.getByTestId("status").textContent).toBe("ready");
    expect(listSessions.mock.calls).toEqual([["hub-1"]]);
  });

  it("add shows a new session first; remove deletes it on the server and drops it", async () => {
    const { api } = signedInFakeApi({ sessions: seeded });
    renderWithApi(
      <ChatSessionsProvider hubId="hub-1">
        <Probe />
      </ChatSessionsProvider>,
      api
    );
    await screen.findByText("ready");

    fireEvent.click(screen.getByText("add"));
    expect(screen.getByTestId("sessions").textContent).toBe("New,Hub one");

    fireEvent.click(screen.getByText("remove-first"));
    await waitFor(() => expect(screen.getByTestId("sessions").textContent).toBe("Hub one"));
    expect(api.state.sessions.some((s) => s.id === "new")).toBe(false);
  });

  it("rename gives a session its new title on the server and in the list, where it keeps its place", async () => {
    const { api } = signedInFakeApi({ sessions: seeded });
    renderWithApi(
      <ChatSessionsProvider hubId="hub-1">
        <Probe />
      </ChatSessionsProvider>,
      api
    );
    await screen.findByText("ready");
    fireEvent.click(screen.getByText("add"));

    fireEvent.click(screen.getByText("rename-last"));

    await waitFor(() => expect(screen.getByTestId("sessions").textContent).toBe("New,Renamed"));
    expect(api.state.sessions.find((s) => s.id === "h1")?.title).toBe("Renamed");
  });
});
