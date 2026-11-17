import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { fakeHub, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../layout";
import HubSettingsPage from "./page";

// WikiProviders and the page read the hub id from the route; nothing here navigates.
const params: { hubId?: string } = {};
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/settings`,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const LAST_HUB_ADMINISTRATOR =
  "This is the hub's last active hub administrator. Name another hub administrator first.";

/** The settings page as the hub's only hub administrator sees it, below the providers and the hub gate. */
function renderAsTheOnlyHubAdministrator() {
  const hub = fakeHub({ name: "Docs" });
  params.hubId = hub.id;
  const { api, user } = signedInFakeApi({
    currentUser: fakeUser({ email: "me@example.com", full_name: "Me" }),
    hubs: [hub],
  });
  api.state.members.push({ hub_id: hub.id, user_id: user.id, role: "admin", created_at: "", updated_at: "" });
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <HubSettingsPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
  return { api, user };
}

describe("HubSettingsPage", () => {
  it("shows the refusal to the last hub administrator who tries to give up the role", async () => {
    const { api, user } = renderAsTheOnlyHubAdministrator();
    api.hubs.assignMember = async () => {
      throw new ApiError(LAST_HUB_ADMINISTRATOR, 400);
    };
    const row = (await screen.findByText("me@example.com")).closest("tr")!;

    fireEvent.click(screen.getByRole("button", { name: /assign role/i }));
    fireEvent.change(screen.getByLabelText("User"), { target: { value: user.id } });
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "editor" } });
    fireEvent.click(screen.getByRole("button", { name: "Assign" }));

    expect(await screen.findByText(LAST_HUB_ADMINISTRATOR)).toBeTruthy();
    // The dialog stays open on the refusal and the member keeps the role in the table.
    expect(screen.getByLabelText("User")).toBeTruthy();
    expect(within(row).getByText("Hub admin")).toBeTruthy();
  });
});
