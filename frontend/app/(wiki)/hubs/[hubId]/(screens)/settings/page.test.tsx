import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError, type GlobalRole, type HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import HubSettingsPage from "./page";

// WikiProviders and the page read the hub id from the route; nothing here navigates.
const params: { hubId?: string } = {};
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/settings`,
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  push.mockClear();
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
  const listUsers = vi.spyOn(api.users, "list");
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <HubSettingsPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
  return { api, hub, user, ann, bob, listUsers };
}

/** Open the dialog for a member's hub role, pick the member and the hub role, and submit. */
function changeRole(userId: string, role: HubRole) {
  fireEvent.click(screen.getByRole("button", { name: /change role/i }));
  fireEvent.change(screen.getByLabelText("Member"), { target: { value: userId } });
  fireEvent.change(screen.getByLabelText("Role"), { target: { value: role } });
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
}

/** Open the dialog for adding a member, type the email address, pick the hub role, and submit. */
function addMember(email: string, role: HubRole) {
  fireEvent.click(screen.getByRole("button", { name: /add member/i }));
  fireEvent.change(screen.getByLabelText("Email address"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Role"), { target: { value: role } });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
}

/** Press Remove in the member's row and confirm in the dialog that opens. */
function removeMember(name: string) {
  fireEvent.click(screen.getByRole("button", { name: `Remove ${name}` }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));
}

/** The table row of the member with this email address. */
const memberRow = (email: string) => within(screen.getByRole("table")).getByText(email).closest("tr")!;

describe("HubSettingsPage", () => {
  it("is called Hub settings in its heading and its breadcrumb, as in the sidebar, and names the hub under it", async () => {
    renderAsHubAdministrator("user");

    expect(await screen.findByRole("heading", { level: 1, name: "Hub settings" })).toBeTruthy();
    const breadcrumb = screen.getByRole("navigation");
    expect(within(breadcrumb).getByText("Docs")).toBeTruthy();
    expect(within(breadcrumb).getByText("Hub settings")).toBeTruthy();
    expect(screen.getAllByText("Docs").length).toBeGreaterThan(1);
  });

  it("shows the refusal to the last hub administrator who tries to give up the role", async () => {
    const { api, user } = renderAsHubAdministrator("user");
    await screen.findByText("me@example.com");
    api.refuse("hubs.assignMember", new ApiError(LAST_HUB_ADMINISTRATOR, 400));

    changeRole(user.id, "editor");

    expect(await screen.findByText(LAST_HUB_ADMINISTRATOR)).toBeTruthy();
    // The dialog stays open on the refusal and the member keeps the role in the table.
    expect(screen.getByLabelText("Member")).toBeTruthy();
    expect(within(memberRow("me@example.com")).getByText("Hub admin")).toBeTruthy();
  });

  it.each<GlobalRole>(["user", "admin"])(
    "loads without the list of users for a hub administrator whose global role is %s, and shows members by name and email address",
    async (globalRole) => {
      const { listUsers } = renderAsHubAdministrator(globalRole);

      await screen.findByText("me@example.com");

      expect(within(memberRow("me@example.com")).getByText("Me")).toBeTruthy();
      expect(within(memberRow("me@example.com")).getByText("Hub admin")).toBeTruthy();
      expect(within(memberRow("ann@example.com")).getByText("Ann")).toBeTruthy();
      expect(within(memberRow("ann@example.com")).getByText("Viewer")).toBeTruthy();
      // Membership is decided inside the hub: the page never asks for the list of users.
      expect(listUsers).not.toHaveBeenCalled();
    }
  );

  it("changes the hub role of a member, picked among the members by name and email address", async () => {
    const { api, hub, user, ann } = renderAsHubAdministrator("user");
    await screen.findByText("me@example.com");

    fireEvent.click(screen.getByRole("button", { name: /change role/i }));
    const offered = within(screen.getByLabelText("Member")).getAllByRole("option") as HTMLOptionElement[];
    expect(offered.map((o) => o.value).filter(Boolean)).toEqual([user.id, ann.id]);
    expect(screen.getByRole("option", { name: "Ann (ann@example.com)" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    changeRole(ann.id, "editor");

    await waitFor(() => expect(within(memberRow("ann@example.com")).getByText("Editor")).toBeTruthy());
    expect(api.state.members).toContainEqual(expect.objectContaining({ hub_id: hub.id, user_id: ann.id, role: "editor" }));
  });

  it.each<GlobalRole>(["user", "admin"])(
    "adds a member by email address for a hub administrator whose global role is %s",
    async (globalRole) => {
      const { api, hub, bob, listUsers } = renderAsHubAdministrator(globalRole);
      await screen.findByText("me@example.com");

      addMember(" Bob@example.com ", "editor");

      await waitFor(() => expect(within(memberRow("bob@example.com")).getByText("Editor")).toBeTruthy());
      expect(within(memberRow("bob@example.com")).getByText("Bob")).toBeTruthy();
      expect(api.state.members).toContainEqual(expect.objectContaining({ hub_id: hub.id, user_id: bob.id, role: "editor" }));
      // The dialog closed itself, and the list of users was never needed.
      expect(screen.queryByLabelText("Email address")).toBeNull();
      expect(listUsers).not.toHaveBeenCalled();
    }
  );

  it("removes a member only after the confirmation", async () => {
    const { api, user } = renderAsHubAdministrator("user");
    await screen.findByText("ann@example.com");

    fireEvent.click(screen.getByRole("button", { name: "Remove Ann" }));
    expect(screen.getByText(/Remove Ann from Docs\?/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.state.members).toHaveLength(2);

    removeMember("Ann");

    await waitFor(() => expect(within(screen.getByRole("table")).queryByText("ann@example.com")).toBeNull());
    expect(api.state.members.map((m) => m.user_id)).toEqual([user.id]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(push).not.toHaveBeenCalled();
  });

  it("shows the refusal to the last hub administrator who tries to remove themselves", async () => {
    const { api } = renderAsHubAdministrator("user");
    await screen.findByText("me@example.com");
    api.refuse("hubs.removeMember", new ApiError(LAST_HUB_ADMINISTRATOR, 400));

    removeMember("Me");

    expect(await screen.findByText(LAST_HUB_ADMINISTRATOR)).toBeTruthy();
    expect(within(memberRow("me@example.com")).getByText("Hub admin")).toBeTruthy();
    expect(api.state.members).toHaveLength(2);
    expect(push).not.toHaveBeenCalled();
  });

  it("takes a hub administrator who removed themselves to the dashboard", async () => {
    const { api, user, ann } = renderAsHubAdministrator("user");
    api.state.members.find((m) => m.user_id === ann.id)!.role = "admin";
    await screen.findByText("me@example.com");

    fireEvent.click(screen.getByRole("button", { name: "Remove Me" }));
    expect(screen.getByText(/Remove yourself from Docs\?/)).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith("/dashboard"));
    expect(api.state.members.map((m) => m.user_id)).toEqual([ann.id]);
    expect(user.id).not.toBe(ann.id);
  });

  it("shows the refusal for an address that belongs to no user, and adds nobody", async () => {
    const { api } = renderAsHubAdministrator("user");
    await screen.findByText("me@example.com");

    addMember("nobody@example.com", "viewer");

    expect(await screen.findByText("No user has this email address.")).toBeTruthy();
    // The dialog stays open with the address in it, so it can be corrected.
    expect((screen.getByLabelText("Email address") as HTMLInputElement).value).toBe("nobody@example.com");
    expect(api.state.members).toHaveLength(2);
    expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(3);
  });
});
