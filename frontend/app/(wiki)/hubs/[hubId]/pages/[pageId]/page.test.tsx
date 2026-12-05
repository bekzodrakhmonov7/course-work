import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError, type HubRole, type UserPublic } from "@/lib/api";
import { fakeDeletedPage, fakeHub, fakeMembership, fakePage, fakeUser } from "@/lib/api/fake";
import { pagesUnder } from "@/lib/deleted-pages";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders, WikiSidebar } from "@/components/shell";
import HubLayout from "../../layout";
import PageLayout from "./layout";
import PageReaderPage from "./page";
import { formatDate } from "@/lib/utils";

// WikiProviders and the page read the hub and the page from the route; the page's actions navigate through the router.
const params: { hubId?: string; pageId?: string } = {};
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/pages/${params.pageId}`,
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  push.mockClear();
  delete params.hubId;
  delete params.pageId;
});

/** The reader of the page in the route, inside the shell and the hub and page layouts, served by `api`. */
function renderReader(api: ReturnType<typeof signedInFakeApi>["api"]) {
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <PageLayout>
          <PageReaderPage />
        </PageLayout>
      </HubLayout>
    </WikiProviders>,
    api
  );
}

/**
 * The page `pageId` of the hub "Docs", which holds Guides > Backend > Migrations written by another editor, as a
 * member with `role` reads it.
 */
function readPage(role: HubRole, pageId: string) {
  const hub = fakeHub({ name: "Docs" });
  const author = fakeUser({ email: "author@example.com" });
  const pages = [
    fakePage({ id: "migrations", hub_id: hub.id, title: "Migrations", parent_id: "backend", created_by_id: author.id }),
    fakePage({ id: "guides", hub_id: hub.id, title: "Guides", created_by_id: author.id }),
    fakePage({ id: "backend", hub_id: hub.id, title: "Backend", parent_id: "guides", created_by_id: author.id }),
  ];
  params.hubId = hub.id;
  params.pageId = pageId;
  const { api, user } = signedInFakeApi({ hubs: [hub], pages, users: [author] });
  api.state.members.push(fakeMembership(hub.id, user.id, role), fakeMembership(hub.id, author.id, "editor"));
  renderReader(api);
  return hub;
}

describe("PageReaderPage", () => {
  it.each<HubRole>(["viewer", "editor"])(
    "shows a %s the path from the top of the hub above the title, each step a link",
    async (role) => {
      const hub = readPage(role, "migrations");

      const path = await screen.findByRole("navigation", { name: "Page path" });
      const steps = [...path.querySelectorAll("a")].map((a) => [a.textContent, a.getAttribute("href")]);
      expect(steps).toEqual([
        ["Guides", `/hubs/${hub.id}/pages/guides`],
        ["Backend", `/hubs/${hub.id}/pages/backend`],
      ]);
      expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Migrations");
    }
  );

  it("shows no path on a top-level page", async () => {
    readPage("viewer", "guides");

    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Guides");
    expect(screen.queryByRole("navigation", { name: "Page path" })).toBeNull();
  });

  it.each<HubRole>(["editor", "admin"])(
    "offers a member with hub role %s Add child page on another editor's page, leading to the new-page form under it",
    async (role) => {
      const hub = readPage(role, "backend");

      fireEvent.click(await screen.findByTitle("Add child page"));
      expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}/pages/new?parent=backend`);
    }
  );

  it("offers a viewer no Add child page", async () => {
    readPage("viewer", "backend");

    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByTitle("Add child page")).toBeNull();
  });
});

const colleague = fakeUser({ email: "colleague@example.com" });

/** The page "Doc" as a member with `role` reads it; `mine` says whether they created it, or a colleague did. */
function readDoc(role: HubRole, { mine }: { mine: boolean }) {
  const hub = fakeHub({ name: "Docs" });
  const page = fakePage({ hub_id: hub.id, title: "Doc" });
  params.hubId = hub.id;
  params.pageId = page.id;
  const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page], users: [colleague] });
  page.created_by_id = mine ? user.id : colleague.id;
  api.state.members.push(fakeMembership(hub.id, user.id, role), fakeMembership(hub.id, colleague.id, "editor"));
  renderReader(api);
}

describe("the Delete button of a page", () => {
  it("shows for a hub administrator on a page someone else created", async () => {
    readDoc("admin", { mine: false });

    expect(await screen.findByTitle("Edit page")).toBeTruthy();
    expect(screen.getByTitle("Delete page")).toBeTruthy();
  });

  it("does not show for another editor, who still edits the page", async () => {
    readDoc("editor", { mine: false });

    expect(await screen.findByTitle("Edit page")).toBeTruthy();
    expect(screen.queryByTitle("Delete page")).toBeNull();
  });

  it("does not show for a viewer, not even on a page they once created", async () => {
    readDoc("viewer", { mine: true });

    expect(await screen.findByRole("heading", { name: "Doc" })).toBeTruthy();
    expect(screen.queryByTitle("Edit page")).toBeNull();
    expect(screen.queryByTitle("Delete page")).toBeNull();
  });
});

/**
 * The page "Backend" of the hub "Docs", with Guides > Backend > Migrations > Schema and Roadmap, as a member with
 * `role` reads it, the sidebar beside it. `mine` says whether they created Backend; a colleague created every other page.
 */
function readBackend(role: HubRole, { mine = true }: { mine?: boolean } = {}) {
  const hub = fakeHub({ name: "Docs" });
  const page = (id: string, title: string, parent_id: string | null = null) =>
    fakePage({ id, hub_id: hub.id, title, parent_id, created_by_id: colleague.id });
  const pages = [
    page("guides", "Guides"),
    page("backend", "Backend", "guides"),
    page("migrations", "Migrations", "backend"),
    page("schema", "Schema", "migrations"),
    page("roadmap", "Roadmap"),
  ];
  params.hubId = hub.id;
  params.pageId = "backend";
  const { api, user } = signedInFakeApi({ hubs: [hub], pages, users: [colleague] });
  if (mine) pages[1].created_by_id = user.id;
  api.state.members.push(fakeMembership(hub.id, user.id, role), fakeMembership(hub.id, colleague.id, "editor"));
  renderWithApi(
    <WikiProviders>
      <WikiSidebar />
      <HubLayout>
        <PageLayout>
          <PageReaderPage />
        </PageLayout>
      </HubLayout>
    </WikiProviders>,
    api
  );
  const parentOf = (id: string) => api.state.pages.find((p) => p.id === id)?.parent_id;
  return { api, hub, parentOf };
}

const pathShown = () =>
  [...screen.getByRole("navigation", { name: "Page path" }).querySelectorAll("a")].map((a) => a.textContent);
/** The links to pages in the sidebar, in the order shown. */
const treeShown = () =>
  screen
    .getAllByRole("link")
    .filter((a) => a.closest("nav[aria-label='Page path']") === null && a.getAttribute("href")?.includes("/pages/"))
    .map((a) => a.textContent);

type Api = ReturnType<typeof readBackend>["api"];

/**
 * The page deleted by `by`, as from another browser, as the server then has it: the page and the pages under it are
 * deleted; the person reading stays signed in.
 */
function deleteAs(api: Api, by: UserPublic, pageId: string) {
  const deleted = fakeDeletedPage({ deleted_by: { id: by.id, email: by.email, full_name: by.full_name } });
  for (const id of [pageId, ...pagesUnder(api.state.pages, pageId)]) api.state.deletedPages[id] = deleted;
}

async function openMove() {
  fireEvent.click(await screen.findByTitle("Move page"));
  return screen.getByRole("dialog", { name: "Move Backend" });
}

describe("moving a page", () => {
  // Its creator, an editor, is offered Move in archived-hub.test.tsx and attachment-list.test.tsx.
  it("offers Move to a hub administrator, on another editor's page", async () => {
    readBackend("admin", { mine: false });

    expect(await screen.findByTitle("Move page")).toBeTruthy();
  });

  it.each<[string, HubRole, boolean]>([
    ["another editor", "editor", false],
    ["a viewer, not even on a page they once created", "viewer", true],
  ])("offers no Move to %s", async (_, role, mine) => {
    readBackend(role, { mine });

    expect(await screen.findByRole("heading", { name: "Backend" })).toBeTruthy();
    expect(screen.queryByTitle("Move page")).toBeNull();
  });

  it("does not offer the page itself or the pages under it, and says how many pages move with it", async () => {
    readBackend("editor");

    const dialog = await openMove();

    expect(within(dialog).getByText("2 pages under it move with it.")).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Child pages of Backend" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Child pages of Migrations" }));
    for (const name of [/Backend/, "Migrations", "Schema"]) {
      expect((within(dialog).getByRole("radio", { name }) as HTMLInputElement).disabled).toBe(true);
    }
    for (const name of ["Top of the hub", /Guides/, "Roadmap"]) {
      expect((within(dialog).getByRole("radio", { name }) as HTMLInputElement).disabled).toBe(false);
    }
  });

  it("puts the page under the page chosen, the pages under it going along; the person stays on it and sees its new path and place in the tree", async () => {
    const { parentOf } = readBackend("editor");

    const dialog = await openMove();
    fireEvent.click(within(dialog).getByRole("radio", { name: "Roadmap" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Move" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect([parentOf("backend"), parentOf("migrations")]).toEqual(["roadmap", "backend"]);
    await waitFor(() => expect(pathShown()).toEqual(["Roadmap"]));
    expect(treeShown()).toEqual(["Guides", "Roadmap", "Backend"]);
    expect(screen.getByRole("heading", { level: 1, name: "Backend" })).toBeTruthy();
    expect(push).not.toHaveBeenCalled();
  });

  it("puts the page at the top of the hub, where it shows no path", async () => {
    const { parentOf } = readBackend("editor");

    const dialog = await openMove();
    fireEvent.click(within(dialog).getByRole("radio", { name: "Top of the hub" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Move" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(parentOf("backend")).toBeNull();
    await waitFor(() => expect(screen.queryByRole("navigation", { name: "Page path" })).toBeNull());
    expect(treeShown()).toEqual(["Backend", "Guides", "Roadmap"]);
  });

  it("sends nothing when the current place is confirmed", async () => {
    const { api } = readBackend("editor");
    const update = vi.spyOn(api.pages, "update");

    const dialog = await openMove();
    fireEvent.click(within(dialog).getByRole("button", { name: "Move" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(update).not.toHaveBeenCalled();
  });

  it("leaves a deleted page out of the tree, the path and the window", async () => {
    const { api } = readBackend("editor");
    deleteAs(api, colleague, "roadmap");

    const dialog = await openMove();

    expect(within(dialog).queryByRole("radio", { name: "Roadmap" })).toBeNull();
    expect(treeShown()).toEqual(["Guides", "Backend"]);
    expect(pathShown()).toEqual(["Guides"]);
  });

  it("shows a refusal by the server in the window and loads the tree again as the server has it", async () => {
    const { api, parentOf } = readBackend("editor");

    const dialog = await openMove();
    // Meanwhile a colleague deleted Roadmap: it is a deleted page, which no page goes under.
    deleteAs(api, colleague, "roadmap");
    api.refuse("pages.update", new ApiError("Parent page not found in this hub", 404));
    fireEvent.click(within(dialog).getByRole("radio", { name: "Roadmap" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Move" }));

    expect(await within(dialog).findByText("Parent page not found in this hub")).toBeTruthy();
    expect(parentOf("backend")).toBe("guides");
    await waitFor(() => expect(within(dialog).queryByRole("radio", { name: "Roadmap" })).toBeNull());
    expect(treeShown()).not.toContain("Roadmap");
    expect(pathShown()).toEqual(["Guides"]);
  });

  it.each<[string, { role: HubRole; mine: boolean }, (api: Api) => void | Promise<void>, string, number, string[]]>([
    [
      "the person lost the right to move it",
      { role: "admin", mine: false },
      (api) => {
        api.state.members.find((m) => m.role === "admin")!.role = "editor";
      },
      "Only the page's creator or a hub administrator may move or delete it",
      403,
      ["Guides", "Backend", "Roadmap"],
    ],
    [
      "the page was deleted",
      { role: "editor", mine: true },
      // In another tab, by the person themselves: a deleted page is not moved.
      (api) => deleteAs(api, api.state.currentUser!, "backend"),
      "Page not found",
      404,
      ["Guides", "Roadmap"],
    ],
    [
      "the page chosen was moved under the page",
      { role: "editor", mine: true },
      (api) => {
        api.state.pages.find((p) => p.id === "roadmap")!.parent_id = "migrations";
      },
      "Cannot set a descendant page as parent",
      400,
      ["Guides", "Backend"],
    ],
  ])("shows the server's refusal in the window when meanwhile %s, and loads the tree again", async (_, as, meanwhile, reason, status, tree) => {
    const { api, parentOf } = readBackend(as.role, { mine: as.mine });
    const list = vi.spyOn(api.pages, "list");

    const dialog = await openMove();
    await meanwhile(api);
    api.refuse("pages.update", new ApiError(reason, status));
    const listedBefore = list.mock.calls.length;
    fireEvent.click(within(dialog).getByRole("radio", { name: "Roadmap" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Move" }));

    expect(await within(dialog).findByText(reason)).toBeTruthy();
    await waitFor(() => expect(list.mock.calls.length).toBeGreaterThan(listedBefore));
    await waitFor(() => expect(treeShown()).toEqual(tree));
    expect(parentOf("backend")).not.toBe("roadmap");
  });
});

describe("deleting a page", () => {
  afterEach(() => vi.useRealTimers());

  it("names the child pages that go with it and the date until which it can be restored, then lands on the hub", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-18T10:00:00Z"));
    const hub = fakeHub({ name: "Docs" });
    const page = fakePage({ hub_id: hub.id, title: "Doc" });
    const child = fakePage({ hub_id: hub.id, title: "Child", parent_id: page.id });
    const grandchild = fakePage({ hub_id: hub.id, title: "Grandchild", parent_id: child.id });
    const beside = fakePage({ hub_id: hub.id, title: "Beside" });
    params.hubId = hub.id;
    params.pageId = page.id;
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page, child, grandchild, beside] });
    api.state.members.push(fakeMembership(hub.id, user.id, "admin"));
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <PageLayout>
            <PageReaderPage />
          </PageLayout>
        </HubLayout>
      </WikiProviders>,
      api
    );

    fireEvent.click(await screen.findByTitle("Delete page"));

    const consequence = (await screen.findByRole("note")).textContent;
    expect(consequence).toContain("2 child pages go with it");
    expect(consequence).toContain(`It can be restored until ${formatDate("2026-12-18T10:00:00Z")}`);
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    // The page alone is asked to be deleted; the server takes the pages under it with it.
    expect(Object.keys(api.state.deletedPages)).toEqual([page.id]);
  });

  it("names the date that follows from the period of restoring a system administrator set", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-18T10:00:00Z"));
    const hub = fakeHub({ name: "Docs" });
    const page = fakePage({ hub_id: hub.id, title: "Doc" });
    params.hubId = hub.id;
    params.pageId = page.id;
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page], restorableDays: 7 });
    api.state.members.push(fakeMembership(hub.id, user.id, "admin"));
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <PageLayout>
            <PageReaderPage />
          </PageLayout>
        </HubLayout>
      </WikiProviders>,
      api
    );

    fireEvent.click(await screen.findByTitle("Delete page"));

    expect((await screen.findByRole("note")).textContent).toContain(`It can be restored until ${formatDate("2026-11-25T10:00:00Z")}`);
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}`));
  });

  it("names the date that follows from the period in force when the confirmation opens, set since the page was opened", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-18T10:00:00Z"));
    const hub = fakeHub({ name: "Docs" });
    const page = fakePage({ hub_id: hub.id, title: "Doc" });
    params.hubId = hub.id;
    params.pageId = page.id;
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page] });
    api.state.members.push(fakeMembership(hub.id, user.id, "admin"));
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <PageLayout>
            <PageReaderPage />
          </PageLayout>
        </HubLayout>
      </WikiProviders>,
      api
    );
    const deleteButton = await screen.findByTitle("Delete page");

    // A system administrator shortens the period while the page is open.
    api.state.restorableDays = 3;
    fireEvent.click(deleteButton);

    const consequence = await screen.findByRole("note");
    expect(consequence.textContent).toContain(`It can be restored until ${formatDate("2026-11-21T10:00:00Z")}`);
  });
});
