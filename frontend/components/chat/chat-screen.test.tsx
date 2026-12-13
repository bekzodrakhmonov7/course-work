import "@/test/dialog-polyfills";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ChatMessagePublic, ChatSessionPublic, ChatSource, ModelPolicy } from "@/lib/api";
import {
  fakeChatSource,
  fakeHub,
  fakeHubModels,
  fakeMembership,
  fakeQuote,
  HUB_WITHOUT_EMBEDDING_MODEL,
  notFoundAnswer,
  quotedAnswer,
  type FakeApi,
} from "@/lib/api/fake";
import {
  AI_NOTICE_CHANGED,
  AI_NOTICE_NOT_ACKNOWLEDGED,
  ADDRESS_RATE,
  ApiError,
  limitRefusal,
  QUESTION_RATE,
} from "@/lib/api/errors";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { HUB_CHECK_MS, WikiProviders, WikiSidebar } from "@/components/shell";
import HubLayout from "@/app/(wiki)/hubs/[hubId]/layout";
import { ChatScreen } from "./chat-screen";
import { ChatPanel } from "./chat-panel";
import { CHECKING_PLACEHOLDER, removedNote, uncheckedNote } from "./answer-parts";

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
function renderChat({
  archived,
  open,
  withoutEmbeddingModel = false,
  storedSources = null,
  storedModel = null,
  acknowledged = true,
  keptDays = 365,
  noticeReadAfter,
  noticeReadFailsOnce = false,
  questionMaxChars,
  policy = "any_configured_provider",
}: {
  archived: boolean;
  open: boolean;
  /** Whether the server serves the hub as without its embedding model. */
  withoutEmbeddingModel?: boolean;
  storedSources?: ChatMessagePublic["sources"];
  /** The model label stored with the answer. */
  storedModel?: ChatMessagePublic["model"];
  /** Whether the viewer has acknowledged the AI notice. */
  acknowledged?: boolean;
  /** The period of question records in force. */
  keptDays?: number;
  /** Holds the reading of the AI notice until it settles. */
  noticeReadAfter?: Promise<void>;
  /** Whether the first reading of the AI notice fails, as when the network is down. */
  noticeReadFailsOnce?: boolean;
  /** The longest question the installation sets. */
  questionMaxChars?: number;
  /** The hub's model policy; under "local only" it is indexed by the default embedding model. */
  policy?: ModelPolicy;
}) {
  const hub = fakeHub({
    name: "Docs",
    archived_at: archived ? ARCHIVED_AT : null,
    without_embedding_model: withoutEmbeddingModel,
  });
  const { api, user } = signedInFakeApi({ hubs: [hub], questionRecordsKeptDays: keptDays });
  if (!acknowledged) api.state.aiNoticeNotAcknowledgedBy.push(user.id);
  if (questionMaxChars !== undefined) api.state.assistant.question_max_chars = questionMaxChars;
  if (noticeReadAfter) {
    const read = api.aiNotice.read;
    api.aiNotice.read = async () => {
      await noticeReadAfter;
      return read();
    };
  }
  if (noticeReadFailsOnce) {
    const read = api.aiNotice.read;
    api.aiNotice.read = async () => {
      api.aiNotice.read = read;
      throw new Error("network down");
    };
  }
  api.state.hubModels[hub.id] =
    policy === "local_only"
      ? fakeHubModels({ policy })
      : fakeHubModels({ policy, embedding_model: { provider: "cloud", name: "cloud-embedding" } });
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
    parts: null,
    grounded: null,
    model: null,
    created_at: "",
    updated_at: "",
  });
  api.state.sessions.push(session);
  api.state.messages.push(message("m1", "user", "What is a hub?"), {
    ...message("m2", "assistant", "A hub is a space."),
    sources: storedSources,
    model: storedModel,
  });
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
  return { api, hub, user };
}

const NAMES_NO_PASSAGE =
  "This answer names no passage of the hub, so it may not come from the hub's documentation.";

const HUB_ID = "hub-docs";

/**
 * An answer stored before answers were built from quotes, as the chat panel shows it read back: its text naming the
 * passages `sources`, grounded when it names any.
 */
function showStoredBefore(content: string, sources: ChatSource[] = []) {
  const { api } = signedInFakeApi();
  const answer: ChatMessagePublic = {
    id: "a1",
    session_id: "s1",
    role: "assistant",
    content,
    sources,
    grounded: sources.length > 0,
    parts: null,
    model: null,
    created_at: "",
    updated_at: "",
  };
  renderWithApi(<ChatPanel messages={[answer]} status="idle" streamingId={null} error={null} onSend={() => {}} />, api);
}

/** The short line under the question box once the AI notice is acknowledged. */
const SHORT_LINE = "AI answers may be wrong · Your questions are recorded · Details";

/** Matches the paragraph whose whole text, its "Details" included, is the short line. */
const isShortLine = (_: string, element: Element | null) =>
  element?.tagName === "P" && element.textContent === SHORT_LINE;

/** The question box as it is now, taking questions or not. */
const theBox = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Question" });

/** The question box once it takes questions: the AI notice is read and acknowledged. */
async function questionBox(): Promise<HTMLTextAreaElement> {
  const box = await screen.findByRole<HTMLTextAreaElement>("textbox", { name: "Question" });
  await waitFor(() => expect(box.disabled).toBe(false));
  return box;
}

/** Asks `question` in the open chat session. */
async function ask(question: string) {
  const box = await questionBox();
  fireEvent.change(box, { target: { value: question } });
  fireEvent.submit(box.closest("form")!);
}

const WITHOUT_EMBEDDING_MODEL_NOTE =
  "This hub's search is unavailable, so no question can be asked in it now. A system administrator can restore it.";

/** The hub served from now on as without its embedding model or with it again, as after a provider is switched. */
const serveWithoutEmbeddingModel = (api: FakeApi, without: boolean) => {
  api.state.hubs[0].without_embedding_model = without;
};

/** The server's refusal of a question from a user whose acknowledgment does not cover the AI notice as it is now. */
const NOT_ACKNOWLEDGED = new ApiError('Read the AI notice and press "I understand" before you ask.', 403, undefined, {
  code: AI_NOTICE_NOT_ACKNOWLEDGED,
});

describe("ChatScreen", () => {
  it("takes a question in a hub that is not archived", async () => {
    renderChat({ archived: false, open: true });

    expect(await screen.findByText("A hub is a space.")).toBeTruthy();
    expect(screen.getByPlaceholderText("Ask about Docs")).toBeTruthy();
    expect(screen.queryByText(/this hub is archived/i)).toBeNull();
  });

  it("invites, where no chat session is open, a question about the hub by its name", async () => {
    renderChat({ archived: false, open: false });

    expect(await screen.findByRole("heading", { name: "Ask about Docs" })).toBeTruthy();
    expect((await questionBox()).placeholder).toBe("Ask about Docs");
  });

  it('shows a question that ends "not found" as an answer of one sentence without sources', async () => {
    const { api } = renderChat({ archived: false, open: true });
    api.state.chatReplies = notFoundAnswer("Docs");

    await ask("Who are you?");

    const sentence = await screen.findByText('I couldn\'t find an answer to this in the "Docs" hub.');
    expect(sentence.closest(".chat-markdown")).toBeTruthy();
    expect(screen.queryAllByRole("link").filter((link) => link.getAttribute("href")?.includes("/pages/"))).toEqual([]);
  });

  it("shows under a grounded answer each source it named with its number, two passages of one attachment as two, in an answer stored before answers were built from quotes", async () => {
    const hub = { id: HUB_ID };
    const handbook = { hub_id: hub.id, source_type: "attachment", attachment_id: "att-1", title: "handbook.pdf" };
    showStoredBefore("Hubs hold pages [1] and files [3].", [
      fakeChatSource({ ...handbook, chunk_id: "c1", number: 1 }),
      fakeChatSource({ ...handbook, chunk_id: "c3", number: 3 }),
    ]);

    await screen.findByText("Hubs hold pages", { exact: false });
    const chips = (await screen.findAllByRole("link")).filter(
      (a) => a.textContent?.includes("handbook.pdf") && !a.closest(".chat-markdown")
    );
    expect(chips.map((chip) => chip.textContent?.replace("attach_file", ""))).toEqual(["1 handbook.pdf", "3 handbook.pdf"]);
    expect(screen.queryByText(NAMES_NO_PASSAGE)).toBeNull();
  });

  it("makes each number of a complete answer that names one of its sources a link leading where that source leads, in an answer stored before answers were built from quotes", async () => {
    const hub = { id: HUB_ID };
    const page = fakeChatSource({ hub_id: hub.id, page_id: "p-1", chunk_id: "c1", number: 1, title: "Hubs", content: "" });
    const handbook = fakeChatSource({
      hub_id: hub.id,
      source_type: "attachment",
      page_id: "p-2",
      attachment_id: "att-1",
      chunk_id: "c3",
      number: 3,
      title: "handbook.pdf",
    });
    showStoredBefore(
      "Hubs hold **pages** [1][3], not [2]. See [3](manual) and `arr[1]`.",
      [page, handbook]
    );

    const answer = (await screen.findByText("pages")).closest(".chat-markdown") as HTMLElement;
    expect(answer.querySelector("strong")?.textContent).toBe("pages");
    const links = [...answer.querySelectorAll("a")];
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["1", `/hubs/${hub.id}/pages/p-1`],
      ["3", `/hubs/${hub.id}/pages/p-2`],
      ["3", `/hubs/${hub.id}/pages/p-2`],
    ]);
    expect(answer.querySelectorAll("button")).toHaveLength(0);
    expect(answer.textContent).toBe("Hubs hold pages 13, not 2. See 3(manual) and arr[1].");
  });

  it("shows on pointing at a source, or on focusing it, the version its passage came from and the passage's text, in an answer stored before answers were built from quotes", async () => {
    const hub = { id: HUB_ID };
    const page = fakeChatSource({
      hub_id: hub.id,
      page_id: "p-1",
      chunk_id: "c1",
      number: 1,
      title: "Hubs",
      content: "A hub holds pages and their files.",
      version: 3,
    });
    showStoredBefore("Hubs hold pages [1].", [page]);

    const answer = (await screen.findByText(/Hubs hold pages/)).closest(".chat-markdown") as HTMLElement;
    const chip = screen.getAllByRole("link").find((a) => !answer.contains(a) && a.textContent?.includes("Hubs"))!;
    expect(chip.textContent?.replace("description", "")).toBe("1 Hubs");
    expect(screen.queryByRole("tooltip")).toBeNull();

    fireEvent.mouseEnter(chip);
    expect(screen.getByRole("tooltip").textContent).toBe("Version 3A hub holds pages and their files.");
    fireEvent.mouseLeave(chip);
    expect(screen.queryByRole("tooltip")).toBeNull();

    const number = answer.querySelector("a")!;
    fireEvent.focus(number);
    expect(screen.getByRole("tooltip").textContent).toBe("Version 3A hub holds pages and their files.");
    fireEvent.blur(number);
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("shows the popover of a source stored without a version with the passage's text alone", async () => {
    const hubId = "hub-docs";
    renderChat({
      archived: false,
      open: true,
      storedSources: [
        fakeChatSource({ hub_id: hubId, page_id: "p-1", number: null, title: "About hubs page", content: "Hubs hold pages." }),
      ],
    });

    fireEvent.mouseEnter((await screen.findByText("About hubs page")).closest("a")!);

    expect(screen.getByRole("tooltip").textContent).toBe("Hubs hold pages.");
  });

  it("marks with a dot the sources whose version is no longer current, and only those, the popover still saying only the version", async () => {
    const hubId = "hub-docs";
    renderChat({
      archived: false,
      open: true,
      storedSources: [
        fakeChatSource({ hub_id: hubId, chunk_id: "c1", number: 1, title: "Hub rules", version: 2, outdated: true, content: "Old." }),
        fakeChatSource({ hub_id: hubId, chunk_id: "c2", number: 2, title: "Page rules", version: 4, outdated: false }),
      ],
    });

    const changed = await screen.findByRole("link", { name: /Hub rules/ });
    const current = screen.getByRole("link", { name: /Page rules/ });
    expect(within(changed).getByLabelText("Changed since this answer")).toBeTruthy();
    expect(within(current).queryByLabelText("Changed since this answer")).toBeNull();
    fireEvent.mouseEnter(changed);
    expect(screen.getByRole("tooltip").textContent).toBe("Version 2Old.");
  });

  it("leads from a source and its number to the wiki view of the page as it is, an attachment's to the page it belongs to, downloading nothing, in an answer stored before answers were built from quotes", async () => {
    const hub = { id: HUB_ID };
    const page = fakeChatSource({
      hub_id: hub.id,
      page_id: "p-1",
      chunk_id: "c1",
      number: 1,
      title: "Hubs",
      content: "A hub holds the pages and files of one team, kept apart from the pages of every other team.",
    });
    const handbook = fakeChatSource({
      hub_id: hub.id,
      source_type: "attachment",
      page_id: "p-2",
      attachment_id: "att-1",
      chunk_id: "c2",
      number: 2,
      title: "handbook.pdf",
      content: "The handbook says a hub holds pages.",
    });
    showStoredBefore("Hubs hold pages [1] and files [2].", [page, handbook]);

    await screen.findByText("Hubs hold pages", { exact: false });
    const hrefs = screen
      .getAllByRole("link")
      .filter((a) => a.closest(".chat-markdown") || /Hubs|handbook\.pdf/.test(a.textContent ?? ""))
      .map((a) => [a.textContent?.replace(/description|attach_file/, ""), a.getAttribute("href")]);
    expect(hrefs).toEqual([
      ["1", `/hubs/${hub.id}/pages/p-1`],
      ["2", `/hubs/${hub.id}/pages/p-2`],
      ["1 Hubs", `/hubs/${hub.id}/pages/p-1`],
      ["2 handbook.pdf", `/hubs/${hub.id}/pages/p-2`],
    ]);
    expect(screen.queryAllByRole("button").filter((b) => /handbook|^\d+$/.test(b.textContent ?? ""))).toEqual([]);
  });

  it("shows a source whose page or attachment is deleted, and its number, as no link, the popover keeping the text and saying which is deleted, in an answer stored before answers were built from quotes", async () => {
    const hub = { id: HUB_ID };
    const page = fakeChatSource({
      hub_id: hub.id,
      page_id: "p-1",
      chunk_id: "c1",
      number: 1,
      title: "Hubs",
      content: "A hub holds pages.",
      version: 3,
      gone: "page",
    });
    const handbook = fakeChatSource({
      hub_id: hub.id,
      source_type: "attachment",
      page_id: "p-2",
      attachment_id: "att-1",
      chunk_id: "c2",
      number: 2,
      title: "handbook.pdf",
      content: "The handbook says so.",
      gone: "attachment",
    });
    const kept = fakeChatSource({ hub_id: hub.id, page_id: "p-3", chunk_id: "c3", number: 3, title: "Rules" });
    showStoredBefore("Hubs hold pages [1] and files [2], by rules [3].", [page, handbook, kept]);

    const answer = (await screen.findByText(/Hubs hold pages/)).closest(".chat-markdown") as HTMLElement;
    const links = screen.getAllByRole("link").map((a) => a.textContent?.replace(/description|attach_file/, ""));
    expect(links.filter((t) => /Hubs|handbook|Rules|^\d$/.test(t ?? ""))).toEqual(["3", "3 Rules"]);

    const chip = [...document.querySelectorAll<HTMLElement>("span[tabindex]")].find((c) => c.textContent?.includes("Hubs"))!;
    fireEvent.mouseEnter(chip);
    expect(screen.getByRole("tooltip").textContent).toBe("Version 3A hub holds pages.Page deleted");
    fireEvent.mouseLeave(chip);

    const number = within(answer).getByText("2");
    fireEvent.focus(number);
    expect(screen.getByRole("tooltip").textContent).toBe("The handbook says so.Attachment deleted");
  });

  describe("an answer built from quotes", () => {
    it("shows each sentence followed by its quotes, open, word for word, each leading to its page with its version", async () => {
      const { api, hub } = renderChat({ archived: false, open: true });
      const rule = fakeQuote(1, "A hub holds the pages of one team.", { hub_id: hub.id, page_id: "p-1", title: "Hub rules", version: 3 });
      const handbook = fakeQuote(2, "Files are kept with their page.", {
        hub_id: hub.id,
        page_id: "p-2",
        source_type: "attachment",
        attachment_id: "att-1",
        title: "handbook.pdf",
      });
      api.state.chatReplies = quotedAnswer([
        ["A hub holds a team's pages.", [1], [rule]],
        ["Files stay with their page.", [2], [handbook]],
      ]);

      await ask("What does a hub hold?");

      const first = await screen.findByText("A hub holds a team's pages.");
      const quotes = screen.getAllByRole("blockquote");
      expect(quotes.map((q) => q.textContent)).toEqual(["A hub holds the pages of one team.", "Files are kept with their page."]);
      expect(first.parentElement!.contains(quotes[0])).toBe(true);
      const sourceLinks = screen
        .getAllByRole("link")
        .filter((a) => /Hub rules|handbook\.pdf/.test(a.textContent ?? ""))
        .map((a) => [a.textContent?.replace(/description|attach_file/, ""), a.getAttribute("href")]);
      expect(sourceLinks).toEqual([
        ["Hub rules", `/hubs/${hub.id}/pages/p-1`],
        ["handbook.pdf", `/hubs/${hub.id}/pages/p-2`],
      ]);
      expect(quotes.map((q) => within(q.closest("figure")!).getByText(/^version \d+$/).textContent)).toEqual([
        "version 3",
        "version 1",
      ]);
    });

    it("hides all the quotes of an answer with its one button, each sentence keeping the numbers of its quotes, and shows them again", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([
        [
          "Hubs hold pages and files.",
          [1, 2],
          [fakeQuote(1, "A hub holds pages.", { title: "Hub rules" }), fakeQuote(2, "Files stay with their page.", { title: "Files" })],
        ],
        ["Leave is 10 days.", [3], [fakeQuote(3, "Leave is 10 days a year.", { title: "Leave" })]],
      ]);

      await ask("What does a hub hold?");
      const first = await screen.findByText("Hubs hold pages and files.");
      expect(screen.getAllByRole("blockquote")).toHaveLength(3);
      expect(screen.queryByTitle(/^Quote \d/)).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "Hide quotes" }));

      expect(screen.queryByRole("blockquote")).toBeNull();
      expect(screen.queryByRole("button", { name: "Hide quotes" })).toBeNull();
      expect(within(first).getByTitle("Quote 1: Hub rules").textContent).toBe("Quote 1");
      expect(within(first).getByTitle("Quote 2: Files").textContent).toBe("Quote 2");
      expect(within(screen.getByText("Leave is 10 days.")).getByTitle("Quote 3: Leave")).toBeTruthy();

      fireEvent.click(screen.getByRole("button", { name: "Show quotes" }));
      expect(screen.getAllByRole("blockquote").map((q) => q.textContent)).toEqual([
        "A hub holds pages.",
        "Files stay with their page.",
        "Leave is 10 days a year.",
      ]);
      expect(screen.queryByTitle(/^Quote \d/)).toBeNull();
    });

    it("hides the quotes of one answer and leaves another answer's shown", async () => {
      const { api } = signedInFakeApi();
      const answer = (id: string, text: string, quote: string): ChatMessagePublic => ({
        id,
        session_id: "s1",
        role: "assistant",
        content: "",
        sources: null,
        parts: [{ kind: "verified", text, quote_numbers: [1], quotes: [fakeQuote(1, quote)] }],
        grounded: true,
        model: null,
        created_at: "",
        updated_at: "",
      });
      renderWithApi(
        <ChatPanel
          messages={[answer("a1", "Hubs hold pages.", "A hub holds pages."), answer("a2", "Leave is 10 days.", "Leave is 10 days a year.")]}
          status="idle"
          streamingId={null}
          error={null}
          onSend={() => {}}
        />,
        api
      );

      const hides = await screen.findAllByRole("button", { name: "Hide quotes" });
      expect(hides).toHaveLength(2);
      fireEvent.click(hides[0]);

      expect(screen.getAllByRole("blockquote").map((q) => q.textContent)).toEqual(["Leave is 10 days a year."]);
      expect(screen.getByRole("button", { name: "Show quotes" })).toBeTruthy();
      expect(screen.getAllByRole("button", { name: "Hide quotes" })).toHaveLength(1);
    });

    it("keeps, with the quotes hidden, the numbers of a removed sentence's quotes after its note and of the unchecked ones after theirs", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([
        ["Hubs hold pages.", [1], [fakeQuote(1, "A hub holds pages.")]],
        { removed: [fakeQuote(2, "Leave is 10 days a year.", { title: "Leave" })] },
        { unchecked: [fakeQuote(3, "Files stay with their page.", { title: "Files" })] },
        { unchecked: [fakeQuote(4, "A page has versions.", { title: "Pages" })] },
      ]);

      await ask("What does a hub hold?");
      fireEvent.click(await screen.findByRole("button", { name: "Hide quotes" }));

      expect(screen.queryByRole("blockquote")).toBeNull();
      expect(within(screen.getByText(removedNote(1))).getByTitle("Quote 2: Leave")).toBeTruthy();
      const unchecked = screen.getByText(uncheckedNote(false, 2));
      expect(within(unchecked).getByTitle("Quote 3: Files")).toBeTruthy();
      expect(within(unchecked).getByTitle("Quote 4: Pages")).toBeTruthy();
    });

    it("points a later sentence to a quote shown before by its number, showing the quote once", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([
        ["Hubs hold pages.", [1], [fakeQuote(1, "A hub holds pages.")]],
        ["Pages belong to one hub.", [1], []],
      ]);

      await ask("What does a hub hold?");

      const later = await screen.findByText("Pages belong to one hub.");
      expect(screen.getAllByRole("blockquote")).toHaveLength(1);
      expect(within(later).getByTitle("Also rests on quote 1, above").textContent).toBe("Quote 1");
    });

    it("shows a removed sentence's quotes standing alone under a small note, never its text", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([
        ["Hubs hold pages.", [1], [fakeQuote(1, "A hub holds pages.")]],
        { removed: [fakeQuote(2, "Leave is 10 days a year.")] },
      ]);

      await ask("What does a hub hold?");

      const note = await screen.findByText(removedNote(1));
      const quotes = screen.getAllByRole("blockquote");
      expect(quotes.map((q) => q.textContent)).toEqual(["A hub holds pages.", "Leave is 10 days a year."]);
      expect(note.closest("div")!.contains(quotes[1])).toBe(true);
      expect(note.closest("div")!.contains(quotes[0])).toBe(false);
    });

    it("shows no bare note for a removed sentence whose quotes were all shown before", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([["Hubs hold pages.", [1], [fakeQuote(1, "A hub holds pages.")]], { removed: [] }]);

      await ask("What does a hub hold?");

      await screen.findByText("Hubs hold pages.");
      expect(screen.queryByText(/A summary sentence was removed here/)).toBeNull();
    });

    it("shows an answer whose every sentence was removed as its quotes, with the note", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([{ removed: [fakeQuote(1, "Leave is 10 days a year.")] }]);

      await ask("How much leave?");

      expect(await screen.findByText(removedNote(1))).toBeTruthy();
      expect(screen.getByRole("blockquote").textContent).toBe("Leave is 10 days a year.");
    });

    it("shows an answer that could not be checked as its quotes alone, under one note saying so", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([
        { unchecked: [fakeQuote(1, "A hub holds pages.")] },
        { unchecked: [fakeQuote(2, "Leave is 10 days a year.")] },
      ]);

      await ask("What does a hub hold?");

      expect(await screen.findAllByText(uncheckedNote(true, 2))).toHaveLength(1);
      expect(screen.getAllByRole("blockquote").map((q) => q.textContent)).toEqual([
        "A hub holds pages.",
        "Leave is 10 days a year.",
      ]);
      expect(screen.queryByText(/A summary sentence was removed here/)).toBeNull();
    });

    it("says of the sentences that could not be checked after ones that were that this part of the answer could not", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([
        ["Hubs hold pages.", [1], [fakeQuote(1, "A hub holds pages.")]],
        { unchecked: [fakeQuote(2, "Leave is 10 days a year.")] },
      ]);

      await ask("What does a hub hold?");

      const note = await screen.findByText(uncheckedNote(false, 1));
      expect(note.textContent).toBe("This part could not be checked against the documentation, so only its quote is shown.");
      expect(note.closest("div")!.contains(screen.getAllByRole("blockquote")[1])).toBe(true);
    });

    it("shows a table row quoted as a table with its headers, and a quote whose version is no longer current marked", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([
        ["Python 3.12.7 is used.", [1], [fakeQuote(1, "python, Version = 3.12.7. python, Used for = services.", { outdated: true })]],
      ]);

      await ask("Which Python?");

      const table = await screen.findByRole("table");
      expect([...table.querySelectorAll("th")].map((th) => th.textContent)).toEqual(["Version", "Used for"]);
      expect([...table.querySelectorAll("td")].map((td) => td.textContent)).toEqual(["3.12.7", "services"]);
      const changed = screen.getByText("Changed since this answer");
      expect(table.closest("figure")!.contains(changed)).toBe(true);
    });

    it("shows a quote whose page is deleted as no link, its title and version still said", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = quotedAnswer([
        ["Hubs hold pages.", [1], [fakeQuote(1, "A hub holds pages.", { title: "Hub rules", version: 2, gone: "page" })]],
      ]);

      await ask("What does a hub hold?");

      const quote = (await screen.findByRole("blockquote")).closest("figure")!;
      expect(within(quote).getByText("Hub rules").closest("a")).toBeNull();
      expect(within(quote).getByText("version 2")).toBeTruthy();
    });

    it("shows the checking placeholder while the next sentence is awaited, and not once the answer is whole", async () => {
      const { api } = signedInFakeApi();
      const answer = (parts: ChatMessagePublic["parts"]): ChatMessagePublic => ({
        id: "a1",
        session_id: "s1",
        role: "assistant",
        content: "",
        sources: null,
        parts,
        grounded: null,
        model: null,
        created_at: "",
        updated_at: "",
      });
      const part = { kind: "verified" as const, text: "Hubs hold pages.", quote_numbers: [1], quotes: [fakeQuote(1, "A hub holds pages.")] };
      const { rerenderWithApi: rerender } = renderWithApi(
        <ChatPanel messages={[answer(null)]} status="streaming" streamingId="a1" error={null} onSend={() => {}} />,
        api
      );
      expect(await screen.findByText(CHECKING_PLACEHOLDER)).toBeTruthy();

      rerender(<ChatPanel messages={[answer([part])]} status="streaming" streamingId="a1" error={null} onSend={() => {}} />);
      expect(screen.getByText("Hubs hold pages.")).toBeTruthy();
      expect(screen.getByText(CHECKING_PLACEHOLDER)).toBeTruthy();

      rerender(<ChatPanel messages={[answer([part])]} status="idle" streamingId={null} error={null} onSend={() => {}} />);
      expect(screen.queryByText(CHECKING_PLACEHOLDER)).toBeNull();
    });
  });

  it("sets apart a number of a complete answer that names no source, not as a link, and says it is not in the documentation, in an answer stored before answers were built from quotes", async () => {
    const hub = { id: HUB_ID };
    const page = fakeChatSource({ hub_id: hub.id, page_id: "p-1", chunk_id: "c1", number: 1, title: "Hubs", content: "" });
    showStoredBefore("Hubs hold **pages** [1], files [7] and [9](x). Use `arr[7]`.", [page]);

    const answer = (await screen.findByText("pages")).closest(".chat-markdown") as HTMLElement;
    const invented = screen.getAllByTitle("Not in the documentation");
    expect(invented.map((n) => [n.textContent, n.getAttribute("aria-label"), n.closest("a, button")])).toEqual([
      ["7", "7: Not in the documentation", null],
      ["9", "9: Not in the documentation", null],
    ]);
    expect([...answer.querySelectorAll("a")].map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["1", `/hubs/${hub.id}/pages/p-1`],
    ]);
    expect(answer.textContent).toBe("Hubs hold pages 1, files 7 and 9(x). Use arr[7].");
    expect(screen.queryByText(NAMES_NO_PASSAGE)).toBeNull();
  });

  it("shows under an answer naming no passage the note, and sets apart the number it invented, in an answer stored before answers were built from quotes", async () => {
    
    showStoredBefore("Hubs are great [4].");

    expect(await screen.findByText(NAMES_NO_PASSAGE)).toBeTruthy();
    expect(screen.getByTitle("Not in the documentation").textContent).toBe("4");
  });

  it("sets apart no number of an answer still arriving or stored before answers named passages", async () => {
    const { api } = signedInFakeApi();
    const message = (id: string, content: string): ChatMessagePublic => ({
      id,
      session_id: "s1",
      role: "assistant",
      content,
      sources: null,
      parts: null,
      grounded: null,
      model: null,
      created_at: "",
      updated_at: "",
    });
    renderWithApi(
      <ChatPanel
        messages={[message("a0", "Stored before [5]."), message("a1", "Arriving [6]")]}
        status="streaming"
        streamingId="a1"
        error={null}
        onSend={() => {}}
      />,
      api
    );

    expect(await screen.findByText("Stored before [5].")).toBeTruthy();
    expect(screen.getByText(/Arriving \[6\]/)).toBeTruthy();
    expect(screen.queryByTitle("Not in the documentation")).toBeNull();
  });

  it("says under an answer that names no passage that it names none, and shows no sources, in an answer stored before answers were built from quotes", async () => {
    
    showStoredBefore("Hubs are great.");

    expect(await screen.findByText(NAMES_NO_PASSAGE)).toBeTruthy();
    expect(screen.getByText("Hubs are great.")).toBeTruthy();
    expect(screen.queryAllByRole("link").filter((a) => a.closest(".chat-markdown"))).toEqual([]);
  });

  it("shows an answer stored before answers named passages with its sources merged as before, one chip per attachment", async () => {
    const hubId = "hub-docs";
    const handbook = { hub_id: hubId, source_type: "attachment", attachment_id: "att-1", title: "handbook.pdf", number: null };
    renderChat({
      archived: false,
      open: true,
      storedSources: [
        fakeChatSource({ ...handbook, chunk_id: "c1" }),
        fakeChatSource({ ...handbook, chunk_id: "c2" }),
        fakeChatSource({ hub_id: hubId, page_id: "p-1", chunk_id: "c3", number: null, title: "About hubs page" }),
      ],
    });

    await screen.findByText("A hub is a space.");
    expect(screen.getAllByText("handbook.pdf", { exact: false })).toHaveLength(1);
    expect(screen.getByText("About hubs page")).toBeTruthy();
  });

  it("shows a not found answer and an answer stored before answers named passages without the note", async () => {
    const { api } = renderChat({ archived: false, open: true });
    api.state.chatReplies = notFoundAnswer("Docs");

    await ask("Who are you?");

    await screen.findByText('I couldn\'t find an answer to this in the "Docs" hub.');
    expect(screen.getByText("A hub is a space.")).toBeTruthy();
    expect(screen.queryByText(NAMES_NO_PASSAGE)).toBeNull();
  });

  describe("the model label", () => {
    const CLOUD_LABEL = "Written by cloud-answering (cloud)";
    const WENT_TO_CLOUD = "Your question was sent to a cloud provider outside the organisation";
    const LOCAL_LABEL = "Written by local-answering (local)";
    const STAYED = "Your question stayed on the organisation's own servers";

    /** The label of the answer written by `written`: which model wrote it, then where the question went. */
    const labelOf = async (written: string) =>
      [...(await screen.findByText(written)).parentElement!.children].map((half) => half.lastChild?.textContent);

    it("shows under an answer stored with its label that label, and under a new one the label its done event gives", async () => {
      const { api } = renderChat({
        archived: false,
        open: true,
        storedModel: { provider: "cloud", name: "cloud-answering", location: "cloud" },
      });
      api.state.chatReplies = quotedAnswer([["Hubs hold pages.", [1], [fakeQuote(1, "A hub holds pages.")]]]);

      expect(await labelOf(CLOUD_LABEL)).toEqual([CLOUD_LABEL, WENT_TO_CLOUD]);
      await ask("What does a hub hold?");

      expect(await labelOf(LOCAL_LABEL)).toEqual([LOCAL_LABEL, STAYED]);
      expect(await labelOf(CLOUD_LABEL)).toEqual([CLOUD_LABEL, WENT_TO_CLOUD]);
    });

    it("shows no label under an answer stored without one, and under a not found sentence no model was asked for only where the question went", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = [
        { type: "not_found", content: `I couldn't find an answer to this in the "Docs" hub.` },
        { type: "done", model: { provider: null, name: null, location: "cloud" } },
      ];

      await ask("Who are you?");

      await screen.findByText('I couldn\'t find an answer to this in the "Docs" hub.');
      expect(screen.queryByText(/Written by/)).toBeNull();
      expect(await screen.findByText("Your question was sent to a cloud provider outside the organisation")).toBeTruthy();
    });

    it("shows under a partial answer that failed the label its error gives", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = [
        { type: "sentence", content: "Hubs hold pages.", quote_numbers: [1], quotes: [fakeQuote(1, "A hub holds pages.")] },
        { type: "error", content: "The AI provider returned an error. Please try again.", model: { provider: "local", name: "local-answering", location: "on_premises" } },
      ];

      await ask("What does a hub hold?");

      await screen.findByText("Hubs hold pages.");
      expect(await labelOf(LOCAL_LABEL)).toEqual([LOCAL_LABEL, STAYED]);
    });

    it("shows under an error before any word where the question went, naming no model", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.state.chatReplies = [
        { type: "error", content: "The AI model did not respond in time. Please try again.", model: { provider: "cloud", name: "cloud-answering", location: "cloud" } },
      ];

      await ask("What does a hub hold?");

      expect(await screen.findByText("Your question was sent to a cloud provider outside the organisation")).toBeTruthy();
      expect(screen.queryByText(/Written by/)).toBeNull();
    });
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
    expect(screen.queryByPlaceholderText("Ask about Docs")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("offers from a chat session a new chat, which is the hub's chat with no session", async () => {
    const { hub } = renderChat({ archived: false, open: true });

    await screen.findByText("A hub is a space.");
    expect(screen.getByRole("link", { name: /New chat$/ }).getAttribute("href")).toBe(`/hubs/${hub.id}/chat`);
  });

  it("offers no new chat where no chat session is open: that is the new chat", async () => {
    renderChat({ archived: false, open: false });

    await screen.findByRole("heading", { name: "Ask about Docs" });
    expect(screen.queryByRole("link", { name: /New chat$/ })).toBeNull();
  });

  it("offers a new chat once the first question of one has made its chat session", async () => {
    const { api } = renderChat({ archived: false, open: false });
    api.state.chatReplies = quotedAnswer([["Hubs hold pages.", [1], [fakeQuote(1, "A hub holds pages.")]]]);

    await ask("What does a hub hold?");

    await screen.findByText("Hubs hold pages.");
    expect(screen.getByRole("link", { name: /New chat$/ })).toBeTruthy();
  });

  it("offers no new chat from a chat session of an archived hub", async () => {
    renderChat({ archived: true, open: true });

    await screen.findByText("A hub is a space.");
    expect(screen.queryByRole("link", { name: /New chat$/ })).toBeNull();
  });

  it("does not offer a new chat session in an archived hub", async () => {
    renderChat({ archived: true, open: false });

    expect(await screen.findByText("About hubs")).toBeTruthy();
    expect(screen.getByText("This hub is archived. No new question can be asked in it.")).toBeTruthy();
    expect(screen.getByText("Your earlier chats in this hub are still here to read.")).toBeTruthy();
    expect(screen.queryByText("Ask about Docs")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it.each([true, false])(
    "says in place of the question box and of a new chat session that the hub's search is unavailable and who can restore it (session open: %s)",
    async (open) => {
      renderChat({ archived: false, open, withoutEmbeddingModel: true });

      if (open) expect(await screen.findByText("A hub is a space.")).toBeTruthy();
      else expect(await screen.findByText("Your earlier chats in this hub are still here to read.")).toBeTruthy();
      expect(screen.getByText(WITHOUT_EMBEDDING_MODEL_NOTE)).toBeTruthy();
      expect(screen.queryByRole("textbox")).toBeNull();
      expect(screen.queryByText("Ask about Docs")).toBeNull();
    }
  );

  it("gives the question box back once the embedding model is available again, without a reload", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    try {
      const { api } = renderChat({ archived: false, open: true, withoutEmbeddingModel: true });
      await screen.findByText(WITHOUT_EMBEDDING_MODEL_NOTE);

      serveWithoutEmbeddingModel(api, false);
      act(() => vi.advanceTimersByTime(HUB_CHECK_MS));

      expect(await screen.findByRole("textbox", { name: "Question" })).toBeTruthy();
      expect(screen.queryByText(WITHOUT_EMBEDDING_MODEL_NOTE)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows why a question was refused when the hub lost its embedding model, and the note in place of the question box", async () => {
    const { api } = renderChat({ archived: false, open: true });
    const box = await questionBox();
    fireEvent.change(box, { target: { value: "And a page?" } });
    serveWithoutEmbeddingModel(api, true);
    api.refuse("chat.sendMessage", new ApiError(HUB_WITHOUT_EMBEDDING_MODEL, 403));

    fireEvent.keyDown(box, { key: "Enter" });

    expect(await screen.findByText(HUB_WITHOUT_EMBEDDING_MODEL)).toBeTruthy();
    expect(await screen.findByText(WITHOUT_EMBEDDING_MODEL_NOTE)).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  describe("a question refused by a limit", () => {
    const zone = process.env.TZ;
    beforeAll(() => {
      process.env.TZ = "Europe/Vilnius";
    });
    afterAll(() => {
      process.env.TZ = zone;
    });
    // Midday of 22 November in Vilnius: 02:00 there on the 23rd is tomorrow.
    beforeEach(() => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-11-22T10:00:00Z"));
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    it("says in the error banner why and until when, in the person's own time, and leaves the question in the box", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.refuse("chat.sendMessage", limitRefusal(ADDRESS_RATE, "2026-11-22T12:05:00Z"));

      await ask("How do I join a hub?");

      expect(await screen.findByText("Too many requests from your network. Try again at 14:05.")).toBeTruthy();
      expect(theBox().value).toBe("How do I join a hub?");
    });

    it("by questions per minute says how many were asked and when to ask again, in the person's own time", async () => {
      const { api } = renderChat({ archived: false, open: true });
      api.refuse("chat.sendMessage", limitRefusal(QUESTION_RATE, "2026-11-22T12:05:00Z", "", { questions: 20 }));

      await ask("How do I join a hub?");

      expect(
        await screen.findByText("You have asked 20 questions in the last minute. You can ask again at 14:05.")
      ).toBeTruthy();
      expect(theBox().value).toBe("How do I join a hub?");
    });

    it.each([
      ["user_daily_tokens", "You have used today's allowance of the assistant. You can ask again at 02:00 tomorrow."],
      ["hub_daily_tokens", "This hub has used today's allowance of the assistant. You can ask again at 02:00 tomorrow."],
    ] as const)("by %s says the allowance is used and that one may ask again tomorrow, in the person's own time", async (code, sentence) => {
      const { api } = renderChat({ archived: false, open: true });
      api.refuse("chat.sendMessage", limitRefusal(code, "2026-11-23T00:00:00Z"));

      await ask("How do I join a hub?");

      expect(await screen.findByText(sentence)).toBeTruthy();
      expect(theBox().value).toBe("How do I join a hub?");
    });
  });

  describe("the question box's length", () => {
    const send = () => screen.getByRole("button", { name: "Send" }) as HTMLButtonElement;

    it("counts nothing below 1,800 characters and counts from 1,800", async () => {
      renderChat({ archived: false, open: true });
      const box = await questionBox();

      fireEvent.change(box, { target: { value: "x".repeat(1799) } });
      expect(screen.queryByText(/\/ 2,000$/)).toBeNull();

      fireEvent.change(box, { target: { value: "x".repeat(1800) } });
      expect(screen.getByText("1,800 / 2,000")).toBeTruthy();
      expect(send().disabled).toBe(false);
    });

    it("sends a question of 2,000 characters", async () => {
      const { api } = renderChat({ archived: false, open: true });

      await ask("x".repeat(2000));

      await waitFor(() => expect(api.state.messages.some((m) => m.content === "x".repeat(2000))).toBe(true));
    });

    it("blocks sending past 2,000 characters, by the button and by Enter, and says so", async () => {
      const { api } = renderChat({ archived: false, open: true });
      const box = await questionBox();
      const before = api.state.messages.length;

      fireEvent.change(box, { target: { value: "x".repeat(2001) } });
      expect(screen.getByText("2,001 / 2,000")).toBeTruthy();
      expect(send().disabled).toBe(true);
      fireEvent.keyDown(box, { key: "Enter" });
      fireEvent.submit(box.closest("form")!);

      expect(api.state.messages.length).toBe(before);
      expect(box.value).toBe("x".repeat(2001));
    });

    it("keeps to the longest question the installation sets", async () => {
      renderChat({ archived: false, open: true, questionMaxChars: 100 });
      const box = await questionBox();

      fireEvent.change(box, { target: { value: "x".repeat(101) } });

      expect(await screen.findByText("101 / 100")).toBeTruthy();
      expect(screen.getByText(/A question can be at most 100 characters long/)).toBeTruthy();
      expect(send().disabled).toBe(true);
    });
  });

  it("still reads, renames and deletes the chat sessions of a hub without its embedding model", async () => {
    const { api } = renderChat({ archived: false, open: true, withoutEmbeddingModel: true });

    expect(await screen.findByText("What is a hub?")).toBeTruthy();
    expect(await screen.findByText("A hub is a space.")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Rename chat: About hubs" }));
    const input = screen.getByLabelText<HTMLInputElement>("Chat session title");
    fireEvent.change(input, { target: { value: "Hubs" } });
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(api.state.sessions.map((s) => s.title)).toEqual(["Hubs"]));
    fireEvent.click(await screen.findByRole("button", { name: "Delete chat: Hubs" }));

    await waitFor(() => expect(api.state.sessions).toEqual([]));
    expect(screen.getByText(WITHOUT_EMBEDDING_MODEL_NOTE)).toBeTruthy();
  });

  describe("the AI notice", () => {
    it("shows a user who never acknowledged it the notice with the period in force over a disabled question box", async () => {
      renderChat({ archived: false, open: true, acknowledged: false, keptDays: 30 });

      const notice = await screen.findByRole("region", { name: "Before you ask" });
      expect(within(notice).getAllByRole("listitem").map((item) => item.querySelector("p")!.textContent)).toEqual([
        "Answers are written by an AI from this hub's pages. They can be wrong or miss something. Before you act on " +
          "anything important, open the source under the answer or ask a person.",
        "Every question and its answer are kept as a record for 30 days, even if you delete the chat.",
        "The hub's administrators may read questions and answers to improve the documentation, and its editors the " +
          "questions that went unanswered; your name is never shown beside a question. System administrators see only " +
          "how many questions you asked and how many tokens their answers used.",
        "Records are used to improve the documentation and the assistant, never to judge you.",
        "Do not put anything personal in a question.",
      ]);
      expect(theBox().disabled).toBe(true);
      expect(theBox().placeholder).toBe("Read the notice above to start asking");
      // The chat session stays readable.
      expect(screen.getByText("A hub is a space.")).toBeTruthy();
    });

    it("numbers the points of the notice and sets the first sentence of each apart, the server's words unchanged", async () => {
      renderChat({ archived: false, open: true, acknowledged: false });

      const notice = await screen.findByRole("region", { name: "Before you ask" });
      const points = within(notice).getAllByRole("listitem");
      expect(points.map((point) => point.firstElementChild!.textContent)).toEqual(["1", "2", "3", "4", "5"]);
      expect(points.map((point) => point.querySelector("p > span")!.textContent)).toEqual([
        "Answers are written by an AI from this hub's pages.",
        "Every question and its answer are kept as a record for 365 days, even if you delete the chat.",
        "The hub's administrators may read questions and answers to improve the documentation, and its editors the " +
          "questions that went unanswered; your name is never shown beside a question.",
        "Records are used to improve the documentation and the assistant, never to judge you.",
        "Do not put anything personal in a question.",
      ]);
    });

    it("says in the question box that it is locked while the notice is due, and where questions go once it is not", async () => {
      renderChat({ archived: false, open: true, acknowledged: false });
      const said = "This hub's questions may be sent to a cloud provider outside the organisation";

      await screen.findByRole("region", { name: "Before you ask" });
      expect(screen.getByText("Locked until you have read the notice")).toBeTruthy();
      expect(screen.queryByText(said)).toBeNull();

      fireEvent.click(screen.getByRole("button", { name: "I understand" }));

      expect(await screen.findByText(said)).toBeTruthy();
      expect(screen.queryByText("Locked until you have read the notice")).toBeNull();
    });

    it('enables and focuses the question box once "I understand" is pressed, and the question is answered', async () => {
      const { api } = renderChat({ archived: false, open: true, acknowledged: false });
      api.state.chatReplies = quotedAnswer([["Hubs are teams.", [1], [fakeQuote(1, "A hub is a team.")]]]);

      fireEvent.click(await screen.findByRole("button", { name: "I understand" }));

      await waitFor(() => expect(screen.queryByRole("region", { name: "Before you ask" })).toBeNull());
      expect(theBox().disabled).toBe(false);
      // The card went with the focus on its button: the focus is where the next question is typed.
      expect(document.activeElement).toBe(theBox());
      await ask("What is a team?");
      expect(await screen.findByText("Hubs are teams.")).toBeTruthy();
    });

    it('shows the notice again with the new period when a question is refused for want of an acknowledgment, and "I understand" lets it be asked', async () => {
      const { api, user } = renderChat({ archived: false, open: true });
      await questionBox();
      // A system administrator changes the period: the acknowledgment made before no longer covers the notice.
      api.state.questionRecordsKeptDays = 30;
      api.state.aiNoticeNotAcknowledgedBy.push(user.id);
      api.refuse("chat.sendMessage", NOT_ACKNOWLEDGED);

      await ask("What is a team?");

      const notice = await screen.findByRole("region", { name: "Before you ask" });
      expect(within(notice).getByText(/kept as a record for 30 days/)).toBeTruthy();
      expect(theBox().disabled).toBe(true);

      api.allow("chat.sendMessage");
      api.state.chatReplies = quotedAnswer([["Hubs are teams.", [1], [fakeQuote(1, "A hub is a team.")]]]);
      fireEvent.click(within(notice).getByRole("button", { name: "I understand" }));
      await waitFor(() => expect(screen.queryByRole("region", { name: "Before you ask" })).toBeNull());
      await ask("What is a team?");
      expect(await screen.findByText("Hubs are teams.")).toBeTruthy();
    });

    it('shows the notice as it is now when the period changed while it was shown, and records "I understand" of that one', async () => {
      const { api } = renderChat({ archived: false, open: true, acknowledged: false });
      const shown = await screen.findByRole("region", { name: "Before you ask" });
      expect(within(shown).getByText(/kept as a record for 365 days/)).toBeTruthy();
      api.state.questionRecordsKeptDays = 30;
      const changed = new ApiError("The AI notice has changed since it was shown. Read it again.", 409, undefined, {
        code: AI_NOTICE_CHANGED,
      });
      api.refuse("aiNotice.acknowledge", changed);

      fireEvent.click(within(shown).getByRole("button", { name: "I understand" }));

      expect(await screen.findByText(/kept as a record for 30 days/)).toBeTruthy();
      expect(theBox().disabled).toBe(true);
      api.allow("aiNotice.acknowledge");
      fireEvent.click(screen.getByRole("button", { name: "I understand" }));
      await waitFor(() => expect(screen.queryByRole("region", { name: "Before you ask" })).toBeNull());
      await questionBox();
    });

    it.each([
      ["local_only", "This hub's questions stay on the organisation's own servers"],
      ["any_configured_provider", "This hub's questions may be sent to a cloud provider outside the organisation"],
    ] as const)("tells a viewer of a hub under %s where its questions go, in the question box", async (policy, said) => {
      renderChat({ archived: false, open: true, policy });
      const box = await questionBox();

      expect(box.closest("form")!.contains(screen.getByText(said))).toBe(true);
    });

    it('shows after "I understand" the short line under the question box in place of the old one', async () => {
      renderChat({ archived: false, open: true, acknowledged: false });
      expect(screen.queryByText(isShortLine)).toBeNull();

      fireEvent.click(await screen.findByRole("button", { name: "I understand" }));

      expect(await screen.findByText(isShortLine)).toBeTruthy();
      expect(screen.getByRole("button", { name: "Details" })).toBeTruthy();
      expect(screen.queryByText(/AI responses are generated/)).toBeNull();
    });

    it("shows a user who never acknowledged it no short line while the notice is still being read", async () => {
      let finishReading!: () => void;
      renderChat({
        archived: false,
        open: true,
        acknowledged: false,
        noticeReadAfter: new Promise((resolve) => (finishReading = resolve)),
      });
      await screen.findByRole("textbox", { name: "Question" });

      expect(screen.queryByText(/AI answers may be wrong/)).toBeNull();

      finishReading();
      expect(await screen.findByRole("region", { name: "Before you ask" })).toBeTruthy();
      expect(screen.queryByText(/AI answers may be wrong/)).toBeNull();
    });

    it('reopens the full notice read only from "Details" in a dialog, and closing it leaves the question box as it was', async () => {
      renderChat({ archived: false, open: true, keptDays: 30 });
      const box = await questionBox();
      fireEvent.change(box, { target: { value: "What is a team?" } });

      fireEvent.click(await screen.findByRole("button", { name: "Details" }));

      const notice = await screen.findByRole("dialog", { name: "Before you ask" });
      expect(within(notice).getByText("AI notice")).toBeTruthy();
      expect(within(notice).getAllByRole("listitem")).toHaveLength(5);
      expect(within(notice).getByText(/kept as a record for 30 days/)).toBeTruthy();
      expect(within(notice).queryByRole("button", { name: "I understand" })).toBeNull();
      expect(within(notice).getByText("You have acknowledged this notice.")).toBeTruthy();
      expect(box.disabled).toBe(false);

      // The cross in its corner and the button under its text both close it.
      const closes = within(notice).getAllByRole("button", { name: "Close" });
      expect(closes).toHaveLength(2);
      fireEvent.click(closes[1]);

      expect(screen.queryByRole("dialog", { name: "Before you ask" })).toBeNull();
      expect(box.disabled).toBe(false);
      expect(box.value).toBe("What is a team?");
      expect(screen.getByText(isShortLine)).toBeTruthy();
    });

    it('says the notice could not be read over a disabled question box, and "Try again" shows it', async () => {
      renderChat({ archived: false, open: true, acknowledged: false, noticeReadFailsOnce: true });

      const alert = await screen.findByText("Could not load the AI notice, so no question can be asked yet.");
      expect(alert.closest("[role=alert]")).toBeTruthy();
      expect(theBox().disabled).toBe(true);
      expect(screen.queryByText(/AI answers may be wrong/)).toBeNull();

      fireEvent.click(screen.getByRole("button", { name: "Try again" }));

      expect(await screen.findByRole("region", { name: "Before you ask" })).toBeTruthy();
      expect(screen.queryByText(/Could not load the AI notice/)).toBeNull();
      expect(theBox().disabled).toBe(true);
    });

    it("says the notice could not be read again after a question refused for want of an acknowledgment, the box disabled and no short line", async () => {
      const { api, user } = renderChat({ archived: false, open: true });
      await questionBox();
      api.state.aiNoticeNotAcknowledgedBy.push(user.id);
      api.refuse("chat.sendMessage", NOT_ACKNOWLEDGED);
      const read = api.aiNotice.read;
      let finishReading!: () => void;
      const held = new Promise<void>((resolve) => (finishReading = resolve));
      api.aiNotice.read = async () => {
        api.aiNotice.read = read;
        await held;
        throw new Error("network down");
      };

      await ask("What is a team?");

      // While it is read again, the acknowledgment made before no longer lets a question be asked.
      await waitFor(() =>
        expect(theBox().disabled).toBe(true)
      );
      expect(screen.queryByText(isShortLine)).toBeNull();
      finishReading();
      expect(await screen.findByText("Could not load the AI notice, so no question can be asked yet.")).toBeTruthy();
      expect(theBox().disabled).toBe(true);
      expect(screen.queryByText(isShortLine)).toBeNull();
    });

    it("shows a user who acknowledged it no notice", async () => {
      renderChat({ archived: false, open: true });

      await screen.findByText("A hub is a space.");
      await questionBox();
      expect(screen.queryByRole("region", { name: "Before you ask" })).toBeNull();
    });
  });
});
