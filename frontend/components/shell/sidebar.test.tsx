import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiSidebar } from "./sidebar";
import { WikiProviders } from "./wiki-providers";

// The sidebar derives everything from the route; New Page navigates through the router.
const params: { hubId?: string; pageId?: string } = {};
// The hub's chat sessions are listed only on its chat page.
const route: { onChat: boolean; path?: string } = { onChat: false };
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => route.path ?? (params.hubId ? `/hubs/${params.hubId}${route.onChat ? "/chat" : ""}` : "/dashboard"),
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  push.mockClear();
  delete params.hubId;
  delete params.pageId;
  route.onChat = false;
  delete route.path;
  sessionStorage.clear();
});

/** Open the switcher at the top of the sidebar, which lists the hubs. */
async function openSwitcher() {
  fireEvent.click(await screen.findByRole("button", { name: /^Switch hub/ }));
}

/**
 * The sidebar as a plain user with hub role `role` in the hub "Docs" sees it inside that hub;
 * `null` renders it outside any hub, for a viewer of "Docs".
 */
function renderSidebar(role: HubRole | null) {
  const hub = fakeHub({ name: "Docs" });
  if (role) params.hubId = hub.id;
  const { api, user } = signedInFakeApi({ hubs: [hub] });
  api.state.members.push(fakeMembership(hub.id, user.id, role ?? "viewer"));
  renderWithApi(
    <WikiProviders>
      <WikiSidebar />
    </WikiProviders>,
    api
  );
}

describe("WikiSidebar", () => {
  it.each(["user", "admin"] as const)("opens the change password form for a user with global role %s", async (role) => {
    const currentUser = fakeUser({ email: "maria.petrova@example.com", role });
    const { api } = signedInFakeApi({ currentUser, hubs: [fakeHub({ name: "Docs" })] });
    renderWithApi(
      <WikiProviders>
        <WikiSidebar />
      </WikiProviders>,
      api
    );

    fireEvent.click(await screen.findByTitle("Change password"));

    expect(screen.getByLabelText("Current password")).toBeTruthy();
    expect(screen.getByLabelText("New password")).toBeTruthy();
  });

  it("hides New Page from a viewer and Users from a plain user", async () => {
    renderSidebar("viewer");

    // The hub's own page list only renders once the hub is ready.
    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.queryByTitle("New Page")).toBeNull();
    expect(screen.queryByTitle("Users")).toBeNull();
  });

  it.each(["admin", "editor"] as const)("links a member with hub role %s to the hub's deleted pages", async (role) => {
    renderSidebar(role);

    const link = await screen.findByTitle("Deleted pages");
    expect(link.getAttribute("href")).toBe(`/hubs/${params.hubId}/deleted-pages`);
  });

  it("does not link a viewer to the deleted pages", async () => {
    renderSidebar("viewer");

    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.queryByTitle("Deleted pages")).toBeNull();
  });

  it("shows New Page to an editor, leading to the new-page route with no parent page, so the page goes to the top of the hub", async () => {
    renderSidebar("editor");

    fireEvent.click(await screen.findByTitle("New Page"));
    expect(push).toHaveBeenCalledWith(`/hubs/${params.hubId}/pages/new`);
    expect(screen.queryByTitle("Users")).toBeNull();
  });

  /** The sidebar of a system administrator at `path`, outside any hub. */
  function renderAsSystemAdministrator(path: string) {
    route.path = path;
    const { api } = signedInFakeApi({ currentUser: fakeUser({ role: "admin" }), hubs: [fakeHub({ name: "Docs" })] });
    renderWithApi(
      <WikiProviders>
        <WikiSidebar />
      </WikiProviders>,
      api
    );
  }

  it("leads a system administrator to the administration from the list of hubs and from inside a hub", async () => {
    renderAsSystemAdministrator("/dashboard");
    expect((await screen.findByTitle("Administration")).getAttribute("href")).toBe("/admin/users");

    cleanup();
    const hub = fakeHub({ name: "Docs" });
    params.hubId = hub.id;
    route.path = `/hubs/${hub.id}`;
    const { api, user } = signedInFakeApi({ currentUser: fakeUser({ role: "admin" }), hubs: [hub] });
    api.state.members.push(fakeMembership(hub.id, user.id, "viewer"));
    renderWithApi(
      <WikiProviders>
        <WikiSidebar />
      </WikiProviders>,
      api
    );
    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.getByTitle("Administration").getAttribute("href")).toBe("/admin/users");
  });

  it("shows the administration's screens only inside it", async () => {
    renderAsSystemAdministrator("/dashboard");
    expect(await screen.findByTitle("Administration")).toBeTruthy();
    expect(screen.queryByTitle("Hub directory")).toBeNull();

    cleanup();
    renderAsSystemAdministrator("/admin/indexing");
    for (const [title, href] of [
      ["Users", "/admin/users"],
      ["Hub directory", "/admin/hubs"],
      ["Security events", "/admin/security-events"],
      ["Indexing", "/admin/indexing"],
      ["Providers", "/admin/providers"],
      ["Usage", "/admin/usage"],
      ["Two-step sign-in", "/admin/two-step-sign-in"],
      ["Link lifetimes", "/admin/link-lifetimes"],
      ["Period of restoring", "/admin/period-of-restoring"],
      ["Question records", "/admin/question-records-period"],
      ["Sessions", "/admin/sessions"],
      ["Attachment limits", "/admin/attachment-limits"],
      ["Indexing settings", "/admin/indexing-settings"],
      ["Assistant", "/admin/assistant"],
      ["Usage limits", "/admin/usage-limits"],
      ["Lockout", "/admin/lockout"],
      ["Password rule", "/admin/password-rule"],
      ["Request limit", "/admin/request-limit"],
      ["Link interval", "/admin/link-interval"],
      ["Mail", "/admin/mail"],
    ]) {
      const link = screen.getAllByTitle(title).find((el) => el.tagName === "A")!;
      expect(link.getAttribute("href")).toBe(href);
    }
    expect(screen.getAllByTitle("Indexing").find((el) => el.tagName === "A")!.getAttribute("aria-current")).toBe("page");
  });

  it("gathers the wiki-wide settings under Settings", async () => {
    renderAsSystemAdministrator("/admin/users");
    const settings = (await screen.findByText("Settings")).parentElement!;

    expect(
      Array.from(settings.querySelectorAll("a")).map((link) => [link.getAttribute("title"), link.getAttribute("href")])
    ).toEqual([
      ["Two-step sign-in", "/admin/two-step-sign-in"],
      ["Link lifetimes", "/admin/link-lifetimes"],
      ["Period of restoring", "/admin/period-of-restoring"],
      ["Question records", "/admin/question-records-period"],
      ["Sessions", "/admin/sessions"],
      ["Attachment limits", "/admin/attachment-limits"],
      ["Indexing settings", "/admin/indexing-settings"],
      ["Assistant", "/admin/assistant"],
      ["Usage limits", "/admin/usage-limits"],
      ["Lockout", "/admin/lockout"],
      ["Password rule", "/admin/password-rule"],
      ["Request limit", "/admin/request-limit"],
      ["Link interval", "/admin/link-interval"],
      ["Mail", "/admin/mail"],
    ]);
  });

  it("leads back from the administration to the place one came from, or to all hubs", async () => {
    renderAsSystemAdministrator("/admin/users");
    expect((await screen.findByText("Back to All hubs")).closest("a")!.getAttribute("href")).toBe("/dashboard");

    cleanup();
    sessionStorage.setItem("wiki_return_to", JSON.stringify({ href: "/hubs/h1/pages/p1", label: "First week" }));
    renderAsSystemAdministrator("/admin/users");
    expect((await screen.findByText("Back to First week")).closest("a")!.getAttribute("href")).toBe("/hubs/h1/pages/p1");
  });

  it("gives a hub administrator who is no system administrator the hub's settings and no administration", async () => {
    renderSidebar("admin");

    expect((await screen.findByTitle("Hub settings")).getAttribute("href")).toBe(`/hubs/${params.hubId}/settings`);
    expect(screen.queryByTitle("Administration")).toBeNull();
    await openSwitcher();
    expect(screen.queryByText("Administration")).toBeNull();
  });

  it("gives an editor no hub settings", async () => {
    renderSidebar("editor");

    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.queryByTitle("Hub settings")).toBeNull();
  });

  it("offers the chat of the hub one is in, and no chat outside a hub", async () => {
    renderSidebar("viewer");

    expect((await screen.findByTitle("Chat")).getAttribute("href")).toBe(`/hubs/${params.hubId}/chat`);

    cleanup();
    localStorage.clear();
    delete params.hubId;
    renderSidebar(null);

    expect(await screen.findByTitle("Hubs")).toBeTruthy();
    expect(screen.queryByTitle("Chat")).toBeNull();
  });

  describe("renaming a chat session", () => {
    /** The sidebar on the chat page of "Docs", where the user has the chat sessions "Holidays" and "Expenses". */
    function renderChatSessions() {
      const hub = fakeHub({ name: "Docs" });
      params.hubId = hub.id;
      route.onChat = true;
      const { api, user } = signedInFakeApi({ hubs: [hub] });
      api.state.members.push(fakeMembership(hub.id, user.id, "viewer"));
      for (const [id, title] of [["s1", "Holidays"], ["s2", "Expenses"]]) {
        api.state.sessions.push({ id, user_id: user.id, hub_id: hub.id, title, created_at: "", updated_at: "" });
      }
      renderWithApi(
        <WikiProviders>
          <WikiSidebar />
        </WikiProviders>,
        api
      );
      return api;
    }

    // A row holds the title and, after it, the icons of its controls.
    const sessionTitles = () =>
      screen
        .getAllByRole("link")
        .filter((a) => a.getAttribute("href")?.includes("?session="))
        .map((a) => a.firstElementChild?.textContent?.trim());

    it("gives the session the title typed in its place and leaves the other sessions as they were", async () => {
      const api = renderChatSessions();

      fireEvent.click(await screen.findByRole("button", { name: "Rename chat: Holidays" }));
      const input = screen.getByLabelText<HTMLInputElement>("Chat session title");
      expect(input.value).toBe("Holidays");
      fireEvent.change(input, { target: { value: "Holiday rules" } });
      fireEvent.submit(input.closest("form")!);

      await waitFor(() => expect(sessionTitles()).toEqual(["Holiday rules", "Expenses"]));
      expect(screen.queryByLabelText("Chat session title")).toBeNull();
      expect(api.state.sessions.map((s) => s.title)).toEqual(["Holiday rules", "Expenses"]);
    });

    it("keeps the title when renaming is given up with Escape, or the title typed is empty", async () => {
      const api = renderChatSessions();
      const renameSession = vi.spyOn(api.chat, "renameSession");

      fireEvent.click(await screen.findByRole("button", { name: "Rename chat: Holidays" }));
      fireEvent.change(screen.getByLabelText("Chat session title"), { target: { value: "Given up" } });
      fireEvent.keyDown(screen.getByLabelText("Chat session title"), { key: "Escape" });
      expect(screen.queryByLabelText("Chat session title")).toBeNull();

      fireEvent.click(screen.getByRole("button", { name: "Rename chat: Holidays" }));
      fireEvent.change(screen.getByLabelText("Chat session title"), { target: { value: "   " } });
      fireEvent.submit(screen.getByLabelText("Chat session title").closest("form")!);

      await waitFor(() => expect(screen.queryByLabelText("Chat session title")).toBeNull());
      expect(sessionTitles()).toEqual(["Holidays", "Expenses"]);
      expect(renameSession).not.toHaveBeenCalled();
    });
  });

  it("lists an archived hub in the switcher, under Archived, after the other hubs", async () => {
    const archived = fakeHub({ name: "Old projects", archived_at: "2026-11-17T09:30:00Z" });
    const live = fakeHub({ name: "Docs" });
    const { api, user } = signedInFakeApi({ hubs: [archived, live] });
    api.state.members.push(fakeMembership(archived.id, user.id), fakeMembership(live.id, user.id));
    renderWithApi(
      <WikiProviders>
        <WikiSidebar />
      </WikiProviders>,
      api
    );

    await openSwitcher();
    // The archived hub is still listed and still opens.
    const archivedLink = await screen.findByTitle("Old projects (archived)");
    expect(archivedLink.getAttribute("href")).toBe(`/hubs/${archived.id}`);
    const heading = screen.getByText("Archived");
    const docs = screen.getByTitle("Docs");
    // Document order: the live hub, the heading, then the archived hub.
    expect(docs.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(heading.compareDocumentPosition(archivedLink) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("has no New Page outside a hub", async () => {
    renderSidebar(null);

    expect(await screen.findByTitle("Hubs")).toBeTruthy();
    expect(screen.queryByTitle("New Page")).toBeNull();
  });

  describe("the page tree", () => {
    /** "Docs" holds Guides > Backend > Migrations and a top-level API; `role` is the user's hub role. */
    function renderTree(role: HubRole, pageId?: string) {
      const hub = fakeHub({ name: "Docs" });
      const guides = fakePage({ id: "guides", hub_id: hub.id, title: "Guides" });
      const backend = fakePage({ id: "backend", hub_id: hub.id, title: "Backend", parent_id: guides.id });
      const migrations = fakePage({ id: "migrations", hub_id: hub.id, title: "Migrations", parent_id: backend.id });
      const apiPage = fakePage({ id: "api", hub_id: hub.id, title: "api" });
      params.hubId = hub.id;
      if (pageId) params.pageId = pageId;
      const { api, user } = signedInFakeApi({ hubs: [hub], pages: [migrations, guides, backend, apiPage] });
      api.state.members.push(fakeMembership(hub.id, user.id, role));
      return renderWithApi(
        <WikiProviders>
          <WikiSidebar />
        </WikiProviders>,
        api
      );
    }

    const pageLinks = () =>
      screen.getAllByRole("link").filter((a) => a.getAttribute("href")?.includes("/pages/")).map((a) => a.textContent);
    const toggle = (title: string) => screen.queryByRole("button", { name: `Child pages of ${title}` });

    it.each(["viewer", "editor"] as const)(
      "shows a %s the top level in alphabetical order; a branch opens and closes, a page without child pages has no toggle",
      async (role) => {
        renderTree(role);

        expect(await screen.findByText("Guides")).toBeTruthy();
        expect(pageLinks()).toEqual(["api", "Guides"]);
        expect(toggle("api")).toBeNull();
        expect(toggle("Guides")!.getAttribute("aria-expanded")).toBe("false");

        fireEvent.click(toggle("Guides")!);
        expect(pageLinks()).toEqual(["api", "Guides", "Backend"]);
        expect(toggle("Guides")!.getAttribute("aria-expanded")).toBe("true");

        fireEvent.click(toggle("Guides")!);
        expect(pageLinks()).toEqual(["api", "Guides"]);
      }
    );

    it("opens the path to a page opened deep in the tree and marks it; branches the person opened stay open between pages", async () => {
      const { rerenderWithApi } = renderTree("viewer");
      // A fresh element each time: React skips re-rendering an element it has already rendered.
      const sidebar = () => (
        <WikiProviders>
          <WikiSidebar />
        </WikiProviders>
      );
      const marked = () => screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");

      fireEvent.click((await screen.findAllByRole("button", { name: "Child pages of Guides" }))[0]);
      expect(pageLinks()).toEqual(["api", "Guides", "Backend"]);

      // The person opens a page two levels further down, in a branch they did not open.
      params.pageId = "migrations";
      rerenderWithApi(sidebar());
      expect(pageLinks()).toEqual(["api", "Guides", "Backend", "Migrations"]);
      expect(marked().map((a) => a.textContent)).toEqual(["Migrations"]);

      // Moving to another page closes nothing.
      params.pageId = "api";
      rerenderWithApi(sidebar());
      expect(pageLinks()).toEqual(["api", "Guides", "Backend", "Migrations"]);
      expect(marked().map((a) => a.textContent)).toEqual(["api"]);
    });

    it("opens the path to the page the sidebar first renders on", async () => {
      renderTree("viewer", "migrations");

      expect(await screen.findByText("Migrations")).toBeTruthy();
      expect(pageLinks()).toEqual(["api", "Guides", "Backend", "Migrations"]);
      expect(toggle("Backend")!.getAttribute("aria-expanded")).toBe("true");
    });
  });

  it("opens two-step sign-in, which says whether an authenticator is set up", async () => {
    const { api } = signedInFakeApi({ hubs: [fakeHub({ name: "Docs" })] });
    renderWithApi(
      <WikiProviders>
        <WikiSidebar />
      </WikiProviders>,
      api
    );

    fireEvent.click(await screen.findByTitle("Two-step sign-in"));

    expect(screen.getByText("No authenticator is set up. Signing in asks for your password only.")).toBeTruthy();
  });
});
