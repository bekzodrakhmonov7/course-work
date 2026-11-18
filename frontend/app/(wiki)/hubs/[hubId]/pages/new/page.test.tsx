import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakePage, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders, WikiSidebar } from "@/components/shell";
import HubLayout from "../../layout";
import NewPagePage from "./page";

// WikiProviders reads the hub id from the route and the form the parent page from the query; the guard redirects through the router.
const params: { hubId?: string; pageId?: string } = {};
let query = new URLSearchParams();
const replace = vi.fn();
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/pages/new`,
  useRouter: () => ({ push, replace, back: vi.fn() }),
  useSearchParams: () => query,
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
  push.mockClear();
  query = new URLSearchParams();
  delete params.pageId;
});

/**
 * The new-page route as a member with `role` reaches it, below the providers and the hub gate, with `search` as its
 * query. The hub "Docs" holds Guides > Backend, written by another editor, and Roadmap at the top.
 */
function renderAsMember(role: HubRole, search = "") {
  const hub = fakeHub({ name: "Docs" });
  const author = fakeUser({ email: "author@example.com" });
  const pages = [
    fakePage({ id: "guides", hub_id: hub.id, title: "Guides", created_by_id: author.id }),
    fakePage({ id: "backend", hub_id: hub.id, title: "Backend", parent_id: "guides", created_by_id: author.id }),
    fakePage({ id: "roadmap", hub_id: hub.id, title: "Roadmap", created_by_id: author.id }),
  ];
  params.hubId = hub.id;
  query = new URLSearchParams(search);
  const { api, user } = signedInFakeApi({ hubs: [hub], pages, users: [author] });
  api.state.members.push({ hub_id: hub.id, user_id: user.id, role, created_at: "", updated_at: "" });
  api.state.members.push({ hub_id: hub.id, user_id: author.id, role: "editor", created_at: "", updated_at: "" });
  // The sidebar stands beside the route; once a page is open, the route is that page's, drawn as nothing here.
  const route = () => (
    <WikiProviders>
      <WikiSidebar />
      <HubLayout>{params.pageId ? null : <NewPagePage />}</HubLayout>
    </WikiProviders>
  );
  const { rerenderWithApi } = renderWithApi(route(), api);
  /** Goes to the same route with another query, as a link does: the route stays mounted. */
  const navigate = (next: string) => {
    query = new URLSearchParams(next);
    rerenderWithApi(route());
  };
  /** Opens the page `pageId`, as the form does once it has created it. */
  const open = (pageId: string) => {
    params.pageId = pageId;
    query = new URLSearchParams();
    rerenderWithApi(route());
  };
  return { api, hub, navigate, open };
}

/** Writes the title and creates the page; resolves to the page saved. */
async function create(api: ReturnType<typeof renderAsMember>["api"], title: string) {
  fireEvent.change(await screen.findByPlaceholderText("Page title"), { target: { value: title } });
  fireEvent.click(screen.getByRole("button", { name: /Create$/ }));
  await waitFor(() => expect(push).toHaveBeenCalled());
  return api.state.pages.find((p) => p.title === title)!;
}

const place = () => screen.getByRole("status", { name: "Where the page will stand" }).textContent;

describe("NewPagePage", () => {
  it("sends a viewer back to the hub instead of showing the editor", async () => {
    const { hub } = renderAsMember("viewer");

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    expect(screen.queryByPlaceholderText("Page title")).toBeNull();
  });

  it("shows an editor the page editor", async () => {
    renderAsMember("editor");

    expect(await screen.findByPlaceholderText("Page title")).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });

  it("creates a page at the top of the hub when the query names no parent page, as New Page in the sidebar leads", async () => {
    const { api, hub } = renderAsMember("editor");

    await screen.findByPlaceholderText("Page title");
    expect(place()).toBe("Top of the hub");
    const page = await create(api, "Glossary");
    expect(page.parent_id).toBeNull();
    expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}/pages/${page.id}`);
  });

  it("creates a child page of the page named in the query, though another editor wrote it", async () => {
    const { api } = renderAsMember("editor", "parent=backend");

    await screen.findByPlaceholderText("Page title");
    expect(place()).toBe("Under: Backend");
    const page = await create(api, "Migrations");
    expect(page.parent_id).toBe("backend");
  });

  it("puts the child page in the sidebar's tree under its parent page, the path to it open, once it is created", async () => {
    const { api, hub, open } = renderAsMember("editor", "parent=backend");

    await screen.findByPlaceholderText("Page title");
    const page = await create(api, "Migrations");
    expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}/pages/${page.id}`);
    open(page.id);

    const tree = screen.getByRole("link", { name: "Migrations" }).closest("li")!.parentElement!.closest("li")!;
    expect(tree.querySelector("a")!.textContent).toBe("Backend");
    for (const parent of ["Guides", "Backend"]) {
      expect(screen.getByRole("button", { name: `Child pages of ${parent}` }).getAttribute("aria-expanded")).toBe("true");
    }
    expect(screen.getByRole("link", { name: "Migrations" }).getAttribute("aria-current")).toBe("page");
  });

  it("follows the query when New Page in the sidebar is used from a child page's form", async () => {
    const { api, navigate } = renderAsMember("editor", "parent=backend");

    await screen.findByPlaceholderText("Page title");
    expect(place()).toBe("Under: Backend");
    navigate("");
    await waitFor(() => expect(place()).toBe("Top of the hub"));
    expect((await create(api, "Glossary")).parent_id).toBeNull();
  });

  it("ignores a parent in the query that is not a page of the hub", async () => {
    const { api } = renderAsMember("editor", "parent=no-such-page");

    await screen.findByPlaceholderText("Page title");
    expect(place()).toBe("Top of the hub");
    expect((await create(api, "Glossary")).parent_id).toBeNull();
  });

  it("lets the parent page be changed through the picker, to another page or to the top of the hub", async () => {
    const { api } = renderAsMember("editor", "parent=backend");

    fireEvent.click(await screen.findByRole("button", { name: "Change where the page will stand" }));
    // The picker opens on the place chosen so far.
    expect((screen.getByRole("radio", { name: /Backend/ }) as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "Roadmap" }));
    fireEvent.click(screen.getByRole("button", { name: "Choose" }));
    await waitFor(() => expect(place()).toBe("Under: Roadmap"));
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Change where the page will stand" }));
    fireEvent.click(screen.getByRole("radio", { name: "Top of the hub" }));
    fireEvent.click(screen.getByRole("button", { name: "Choose" }));
    await waitFor(() => expect(place()).toBe("Top of the hub"));

    fireEvent.click(screen.getByRole("button", { name: "Change where the page will stand" }));
    fireEvent.click(screen.getByRole("radio", { name: "Roadmap" }));
    fireEvent.click(screen.getByRole("button", { name: "Choose" }));
    await waitFor(() => expect(place()).toBe("Under: Roadmap"));
    expect((await create(api, "Q3")).parent_id).toBe("roadmap");
  });
});
