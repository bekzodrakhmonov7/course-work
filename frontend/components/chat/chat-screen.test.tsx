import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import type { ChatMessagePublic, ChatSessionPublic } from "@/lib/api";
import { fakeHub, fakeMembership, notFoundAnswer } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders, WikiSidebar } from "@/components/shell";
import HubLayout from "@/app/(wiki)/hubs/[hubId]/layout";
import { ChatScreen } from "./chat-screen";

// The chat screen reads the hub and the chat session from the route.
const route: { hubId?: string; session?: string } = {};
vi.mock("next/navigation", () => ({
  useParams: () => ({ hubId: route.hubId }),
  usePathname: () => `/hubs/${route.hubId}/chat`,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(route.session ? { session: route.session } : {}),
}));

beforeAll(() => {
  // jsdom has no scrolling; the chat panel scrolls to its last message.
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  delete route.hubId;
  delete route.session;
});

const ARCHIVED_AT = "2026-11-17T09:30:00Z";

/**
 * The chat screen of the hub "Docs" beside the sidebar, as a viewer of the hub sees it, with their
 * chat session "About hubs" and its one question and answer; `open` says whether that session is open.
 */
function renderChat({ archived, open }: { archived: boolean; open: boolean }) {
  const hub = fakeHub({ name: "Docs", archived_at: archived ? ARCHIVED_AT : null });
  const { api, user } = signedInFakeApi({ hubs: [hub] });
  api.state.members.push(fakeMembership(hub.id, user.id, "viewer"));
  const session: ChatSessionPublic = {
    id: "session-about-hubs",
    user_id: user.id,
    hub_id: hub.id,
    title: "About hubs",
    created_at: "",
    updated_at: "",
  };
  const message = (id: string, role: ChatMessagePublic["role"], content: string): ChatMessagePublic => ({
    id,
    session_id: session.id,
    role,
    content,
    sources: null,
    created_at: "",
    updated_at: "",
  });
  api.state.sessions.push(session);
  api.state.messages.push(message("m1", "user", "What is a hub?"), message("m2", "assistant", "A hub is a space."));
  route.hubId = hub.id;
  if (open) route.session = session.id;
  renderWithApi(
    <WikiProviders>
      <WikiSidebar />
      <HubLayout>
        <ChatScreen />
      </HubLayout>
    </WikiProviders>,
    api
  );
  return { api };
}

describe("ChatScreen", () => {
  it("takes a question in a hub that is not archived", async () => {
    renderChat({ archived: false, open: true });

    expect(await screen.findByText("A hub is a space.")).toBeTruthy();
    expect(screen.getByPlaceholderText("Ask anything...")).toBeTruthy();
    expect(screen.queryByText(/this hub is archived/i)).toBeNull();
  });

  it('shows a question that ends "not found" as an answer of one sentence without sources', async () => {
    const { api } = renderChat({ archived: false, open: true });
    api.state.chatReplies = notFoundAnswer("Docs");

    fireEvent.change(await screen.findByPlaceholderText("Ask anything..."), { target: { value: "Who are you?" } });
    fireEvent.submit(screen.getByPlaceholderText("Ask anything...").closest("form")!);

    const sentence = await screen.findByText('I couldn\'t find an answer to this in the "Docs" hub.');
    expect(sentence.closest(".chat-markdown")).toBeTruthy();
    expect(screen.queryAllByRole("link").filter((link) => link.getAttribute("href")?.includes("/pages/"))).toEqual([]);
  });

  it("shows the chat sessions and messages of an archived hub and says it is archived in place of the question box", async () => {
    renderChat({ archived: true, open: true });

    expect(await screen.findByText("What is a hub?")).toBeTruthy();
    expect(await screen.findByText("A hub is a space.")).toBeTruthy();
    expect((await screen.findByText("About hubs")).closest("a")?.getAttribute("href")).toBe(
      `/hubs/${route.hubId}/chat?session=session-about-hubs`
    );
    expect(screen.getByLabelText("Delete chat: About hubs")).toBeTruthy();
    expect(screen.getByText("This hub is archived. No new question can be asked in it.")).toBeTruthy();
    expect(screen.queryByPlaceholderText("Ask anything...")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("does not offer a new chat session in an archived hub", async () => {
    renderChat({ archived: true, open: false });

    expect(await screen.findByText("About hubs")).toBeTruthy();
    expect(screen.getByText("This hub is archived. No new question can be asked in it.")).toBeTruthy();
    expect(screen.getByText("Your earlier chats in this hub are still here to read.")).toBeTruthy();
    expect(screen.queryByText("How can I help you today?")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });
});
