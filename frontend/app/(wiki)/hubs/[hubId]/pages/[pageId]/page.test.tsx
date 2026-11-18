import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import PageLayout from "./layout";
import PageReaderPage from "./page";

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
