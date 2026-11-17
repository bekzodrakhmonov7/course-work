import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { GlobalRole, HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakeUser } from "@/lib/api/fake";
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

/**
 * The settings page as the hub administrator "Me" sees it, below the providers and the hub gate.
 * Ann is a viewer of the hub; Bob is a user who is not a member of it.
 */
function renderAsHubAdministrator(globalRole: GlobalRole) {
  const hub = fakeHub({ name: "Docs" });
  params.hubId = hub.id;
  const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
  const bob = fakeUser({ email: "bob@example.com", full_name: "Bob" });
  const { api, user } = signedInFakeApi({
    currentUser: fakeUser({ email: "me@example.com", full_name: "Me", role: globalRole }),
    users: [ann, bob],
    hubs: [hub],
  });
  api.state.members.push(fakeMembership(hub.id, user.id, "admin"), fakeMembership(hub.id, ann.id, "viewer"));
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <HubSettingsPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
  return { api, hub, user, ann, bob };
}

/** Open the dialog, pick the user and the hub role, and submit. */
function assignRole(userId: string, role: HubRole) {
  fireEvent.click(screen.getByRole("button", { name: /assign role/i }));
  fireEvent.change(screen.getByLabelText("User"), { target: { value: userId } });
  fireEvent.change(screen.getByLabelText("Role"), { target: { value: role } });
  fireEvent.click(screen.getByRole("button", { name: "Assign" }));
}

/** The values the dialog's user picker offers, the placeholder left out. */
function offeredUserIds(): string[] {
  const options = within(screen.getByLabelText("User")).getAllByRole("option") as HTMLOptionElement[];
  return options.map((o) => o.value).filter(Boolean);
}

/** The table row of the member shown by this text: their email, or their user id when the page cannot know more. */
const memberRow = (text: string) => screen.getByText(text).closest("tr")!;

describe("HubSettingsPage", () => {
  it("shows the refusal to the last hub administrator who tries to give up the role", async () => {
    const { user } = renderAsHubAdministrator("user");
    const row = (await screen.findByText("me@example.com")).closest("tr")!;

    assignRole(user.id, "editor");

    expect(await screen.findByText(LAST_HUB_ADMINISTRATOR)).toBeTruthy();
    // The dialog stays open on the refusal and the member keeps the role in the table.
    expect(screen.getByLabelText("User")).toBeTruthy();
    expect(within(row).getByText("Hub admin")).toBeTruthy();
  });

  it("loads for a hub administrator whose global role is user, who sees the members and changes a hub role", async () => {
    const { api, hub, user, ann, bob } = renderAsHubAdministrator("user");
    const listUsers = vi.spyOn(api.users, "list");

    await screen.findByText("me@example.com");
    expect(within(memberRow("me@example.com")).getByText("Hub admin")).toBeTruthy();
    expect(within(memberRow(ann.id)).getByText("Viewer")).toBeTruthy();
    // The list of users is the system administrators': it is not asked for, and nobody outside the hub is offered.
    expect(listUsers).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /assign role/i }));
    expect(offeredUserIds()).toEqual([user.id, ann.id]);
    expect(offeredUserIds()).not.toContain(bob.id);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    assignRole(ann.id, "editor");

    await waitFor(() => expect(within(memberRow(ann.id)).getByText("Editor")).toBeTruthy());
    expect(api.state.members).toContainEqual(expect.objectContaining({ hub_id: hub.id, user_id: ann.id, role: "editor" }));
  });

  it("lets a hub administrator who is a system administrator add a user who is not a member yet", async () => {
    const { user, ann, bob } = renderAsHubAdministrator("admin");
    await screen.findByText("ann@example.com");

    fireEvent.click(screen.getByRole("button", { name: /assign role/i }));
    expect(offeredUserIds()).toEqual([user.id, ann.id, bob.id]);
    expect(screen.getByRole("option", { name: "Bob (bob@example.com)" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    assignRole(bob.id, "viewer");

    expect(await screen.findByText("bob@example.com")).toBeTruthy();
    expect(within(memberRow("bob@example.com")).getByText("Viewer")).toBeTruthy();
  });
});
