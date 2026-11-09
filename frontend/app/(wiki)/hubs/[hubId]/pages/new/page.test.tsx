import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import NewPagePage from "./page";

// WikiProviders reads the hub id from the route; the guard redirects through the router.
const params: { hubId?: string } = {};
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/pages/new`,
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

/** The new-page route as a member with `role` reaches it, below the providers and the hub gate. */
function renderAsMember(role: HubRole) {
  const hub = fakeHub({ name: "Docs" });
  params.hubId = hub.id;
  const { api, user } = signedInFakeApi({ hubs: [hub] });
  api.state.members.push({ hub_id: hub.id, user_id: user.id, role, created_at: "", updated_at: "" });
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <NewPagePage />
      </HubLayout>
    </WikiProviders>,
    api
  );
  return hub;
}

describe("NewPagePage", () => {
  it("sends a viewer back to the hub instead of showing the editor", async () => {
    const hub = renderAsMember("viewer");

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    expect(screen.queryByPlaceholderText("Page title")).toBeNull();
  });

  it("shows an editor the page editor", async () => {
    renderAsMember("editor");

    expect(await screen.findByPlaceholderText("Page title")).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });
});
