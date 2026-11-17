import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub } from "@/lib/api/fake";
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
  api.state.members.push({ hub_id: hub.id, user_id: user.id, role, created_at: "", updated_at: "" });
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
  it("shows a viewer neither Settings nor New Page, but keeps the empty state", async () => {
    renderAsMember("viewer");

    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.queryByTitle("Hub settings")).toBeNull();
    expect(screen.queryByRole("button", { name: /new page/i })).toBeNull();
  });

  it("links to the chat of this hub", async () => {
    renderAsMember("viewer");

    expect((await screen.findByTitle("Chat")).getAttribute("href")).toBe(`/hubs/${params.hubId}/chat`);
  });

  it("shows an editor New Page but not Settings", async () => {
    renderAsMember("editor");

    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.queryByTitle("Hub settings")).toBeNull();
    expect(screen.getAllByRole("button", { name: /new page/i })).toHaveLength(2);
  });

  it("shows a hub admin both Settings and New Page", async () => {
    renderAsMember("admin");

    expect(await screen.findByText("No pages yet")).toBeTruthy();
    expect(screen.getByTitle("Hub settings")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /new page/i })).toHaveLength(2);
  });
});
