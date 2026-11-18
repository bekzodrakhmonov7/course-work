import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import PageLayout from "./layout";
import PageReaderPage from "./page";

// WikiProviders and the page read the hub and the page from the route.
const params: { hubId?: string; pageId?: string } = {};
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/pages/${params.pageId}`,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  delete params.hubId;
  delete params.pageId;
});

/** The page `pageId` of the hub "Docs", which holds Guides > Backend > Migrations, as a member with `role` reads it. */
function readPage(role: HubRole, pageId: string) {
  const hub = fakeHub({ name: "Docs" });
  const pages = [
    fakePage({ id: "migrations", hub_id: hub.id, title: "Migrations", parent_id: "backend" }),
    fakePage({ id: "guides", hub_id: hub.id, title: "Guides" }),
    fakePage({ id: "backend", hub_id: hub.id, title: "Backend", parent_id: "guides" }),
  ];
  params.hubId = hub.id;
  params.pageId = pageId;
  const { api, user } = signedInFakeApi({ hubs: [hub], pages });
  api.state.members.push(fakeMembership(hub.id, user.id, role));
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
});
