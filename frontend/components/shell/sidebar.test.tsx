import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiSidebar } from "./sidebar";
import { WikiProviders } from "./wiki-providers";

// The sidebar derives everything from the route; nothing here navigates.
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
  delete params.hubId;
});

/** The sidebar as a plain user with hub role `role` sees it inside the hub; `null` renders it outside any hub. */
function renderSidebar(role: HubRole | null) {
  const hub = fakeHub({ name: "Docs" });
  if (role) params.hubId = hub.id;
  const { api, user } = signedInFakeApi({ hubs: [hub] });
  if (role) api.state.members.push({ hub_id: hub.id, user_id: user.id, role, created_at: "", updated_at: "" });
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

  it("shows New Page to an editor", async () => {
    renderSidebar("editor");

    expect(await screen.findByTitle("New Page")).toBeTruthy();
    expect(screen.queryByTitle("Users")).toBeNull();
  });

  it("has no New Page outside a hub", async () => {
    renderSidebar(null);

    expect(await screen.findByTitle("Docs")).toBeTruthy();
    expect(screen.queryByTitle("New Page")).toBeNull();
  });
});
