import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "./layout";
import HubDashboardPage from "./page";

// WikiProviders reads the hub id from the route; the page only navigates on click.
const params: { hubId?: string } = {};
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => (params.hubId ? `/hubs/${params.hubId}` : "/dashboard"),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

/** The hub page as a member with `role` sees it, below the providers and the hub gate, as in the app. */
function renderAsMember(role: HubRole) {
  const hub = fakeHub({ name: "Docs" });
  params.hubId = hub.id;
  const { api, user } = signedInFakeApi({ hubs: [hub] });
  api.state.members.push(fakeMembership(hub.id, user.id, role));
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <HubDashboardPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
}

describe("HubDashboardPage", () => {
  // The chat and the hub's settings are in the sidebar, not on the hub's home.
  it("shows a viewer no New Page, but keeps the empty state", async () => {
    renderAsMember("viewer");

    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /new page/i })).toBeNull();
  });

  it.each(["editor", "admin"] as const)("shows a member with hub role %s New Page in the top bar and the empty state", async (role) => {
    renderAsMember(role);

    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /new page/i })).toHaveLength(2);
  });

  it("lists the recently changed pages of every level, the latest change first, not the page tree", async () => {
    const hub = fakeHub({ name: "Docs" });
    params.hubId = hub.id;
    // The server answers the list latest change first.
    const pages = [
      fakePage({ hub_id: hub.id, title: "Migrations", parent_id: "backend", updated_at: "2026-11-18T10:00:00Z" }),
      fakePage({ id: "guides", hub_id: hub.id, title: "Guides", updated_at: "2026-11-17T10:00:00Z" }),
      fakePage({ id: "backend", hub_id: hub.id, title: "Backend", parent_id: "guides", updated_at: "2026-11-16T10:00:00Z" }),
    ];
    const { api, user } = signedInFakeApi({ hubs: [hub], pages });
    api.state.members.push(fakeMembership(hub.id, user.id));
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <HubDashboardPage />
        </HubLayout>
      </WikiProviders>,
      api
    );

    await screen.findByText("Migrations");
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
      "Migrations",
      "Guides",
      "Backend",
    ]);
  });
});
