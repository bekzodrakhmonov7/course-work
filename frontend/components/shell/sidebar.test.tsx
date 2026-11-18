import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakeUser } from "@/lib/api/fake";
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

  it("shows New Page to an editor", async () => {
    renderSidebar("editor");

    expect(await screen.findByTitle("New Page")).toBeTruthy();
    expect(screen.queryByTitle("Users")).toBeNull();
  });

  it("links a system administrator to the hub directory, and a plain user to nothing of the kind", async () => {
    const { api } = signedInFakeApi({ currentUser: fakeUser({ role: "admin" }) });
    renderWithApi(
      <WikiProviders>
        <WikiSidebar />
      </WikiProviders>,
      api
    );

    const link = await screen.findByTitle("Hub directory");
    expect(link.getAttribute("href")).toBe("/admin/hubs");
    expect(link.textContent).toContain("Hub directory");

    cleanup();
    localStorage.clear();
    renderSidebar(null);

    expect(await screen.findByTitle("Docs")).toBeTruthy();
    expect(screen.queryByTitle("Hub directory")).toBeNull();
  });

  it("offers the chat of the hub one is in, and no chat outside a hub", async () => {
    renderSidebar("viewer");

    expect((await screen.findByTitle("Chat")).getAttribute("href")).toBe(`/hubs/${params.hubId}/chat`);

    cleanup();
    localStorage.clear();
    delete params.hubId;
    renderSidebar(null);

    expect(await screen.findByTitle("Docs")).toBeTruthy();
    expect(screen.queryByTitle("Chat")).toBeNull();
  });

  it("has no New Page outside a hub", async () => {
    renderSidebar(null);

    expect(await screen.findByTitle("Docs")).toBeTruthy();
    expect(screen.queryByTitle("New Page")).toBeNull();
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
