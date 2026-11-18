import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import AdminUsersPage from "./page";

// The page only redirects through the router; nothing here navigates.
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const systemAdministrator = () => fakeUser({ email: "root@example.com", full_name: "Root", role: "admin" });

const SELF_HINT = "You cannot deactivate your own account or change your own global role.";

/** Open the edit dialog from the table row that shows `email`. */
async function openEditDialog(email: string) {
  const row = (await screen.findByText(email)).closest("tr")!;
  fireEvent.click(within(row).getByTitle("Edit user"));
}

const rolePicker = () => screen.getByLabelText("Role") as HTMLSelectElement;
const activeCheckbox = () => screen.getByLabelText("Active") as HTMLInputElement;

/** The global role picker lists both global roles by their plain names, all selectable, with no hint. */
function expectPlainRolePicker() {
  const options = within(rolePicker()).getAllByRole("option") as HTMLOptionElement[];
  expect(options.map((o) => o.textContent)).toEqual(["User", "Admin"]);
  expect(options.every((o) => !o.disabled)).toBe(true);
  expect(screen.queryByText(/elevated roles/i)).toBeNull();
}

describe("AdminUsersPage", () => {
  it("renders every user from the API as a table row", async () => {
    const { api } = signedInFakeApi({
      currentUser: systemAdministrator(),
      users: [fakeUser({ email: "ann@example.com", full_name: "Ann" }), fakeUser({ email: "bob@example.com", full_name: "Bob" })],
    });

    renderWithApi(<AdminUsersPage />, api);

    expect(await screen.findByText("ann@example.com")).toBeTruthy();
    expect(screen.getByText("bob@example.com")).toBeTruthy();
    expect(screen.getByText("root@example.com")).toBeTruthy();
    expect(screen.getAllByTitle("Edit user")).toHaveLength(3);
  });

  it("shows the error banner when the user list cannot be loaded", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    api.users.list = async () => {
      throw new ApiError("Permission denied", 403);
    };

    renderWithApi(<AdminUsersPage />, api);

    expect(await screen.findByText("Permission denied")).toBeTruthy();
    expect(screen.queryByTitle("Edit user")).toBeNull();
  });

  it("offers Invite and no way to type a password for someone else", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });

    renderWithApi(<AdminUsersPage />, api);
    await screen.findByText("root@example.com");

    expect(screen.queryByRole("button", { name: /create user/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /invite$/i }));
    expect(screen.getByLabelText("Email")).toBeTruthy();
    expect(screen.queryByLabelText(/password/i)).toBeNull();
  });

  it("a system administrator editing themselves cannot touch their global role or active state", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const update = vi.spyOn(api.users, "update");

    renderWithApi(<AdminUsersPage />, api);
    await openEditDialog("root@example.com");

    expect(rolePicker().disabled).toBe(true);
    expect(activeCheckbox().disabled).toBe(true);
    expect(screen.getByText(SELF_HINT)).toBeTruthy();
    expectPlainRolePicker();

    // The full name stays editable and saves.
    const fullName = screen.getByLabelText("Full name") as HTMLInputElement;
    expect(fullName.disabled).toBe(false);
    fireEvent.change(fullName, { target: { value: "Renamed" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));

    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update.mock.calls[0][1]).toMatchObject({ full_name: "Renamed", role: "admin", is_active: true });
    expect(await screen.findByText("Renamed")).toBeTruthy();
  });

  it("a system administrator editing another system administrator finds nothing disabled", async () => {
    const { api } = signedInFakeApi({
      currentUser: systemAdministrator(),
      users: [fakeUser({ email: "peer@example.com", full_name: "Peer", role: "admin" })],
    });
    const update = vi.spyOn(api.users, "update");

    renderWithApi(<AdminUsersPage />, api);
    await openEditDialog("peer@example.com");

    expect(rolePicker().disabled).toBe(false);
    expect(activeCheckbox().disabled).toBe(false);
    expect(screen.queryByText(SELF_HINT)).toBeNull();
    expectPlainRolePicker();

    // Demote and deactivate the peer.
    fireEvent.change(rolePicker(), { target: { value: "user" } });
    fireEvent.click(activeCheckbox());
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));

    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update.mock.calls[0][1]).toMatchObject({ role: "user", is_active: false });
  });

  it("the first system administrator is edited like any other", async () => {
    const { api } = signedInFakeApi({
      currentUser: systemAdministrator(),
      users: [fakeUser({ email: "founder@example.com", full_name: "Founder", role: "admin" })],
    });

    renderWithApi(<AdminUsersPage />, api);
    await openEditDialog("founder@example.com");

    expect(rolePicker().disabled).toBe(false);
    expect(activeCheckbox().disabled).toBe(false);
    expect(screen.queryByText(SELF_HINT)).toBeNull();
    expectPlainRolePicker();
  });
  describe("authenticators", () => {
    const RESET = "Reset authenticator";
    /** Root and Nina have an authenticator, Omar has none. */
    const wiki = () =>
      signedInFakeApi({
        currentUser: { ...systemAdministrator(), has_authenticator: true },
        users: [
          fakeUser({ email: "nina@example.com", full_name: "Nina", has_authenticator: true }),
          fakeUser({ email: "omar@example.com", full_name: "Omar" }),
        ],
      });
    const rowOf = async (email: string) => (await screen.findByText(email)).closest("tr")!;

    it("says who has an authenticator, and offers the reset for those who do, never on one's own row", async () => {
      const { api } = wiki();

      renderWithApi(<AdminUsersPage />, api);

      const nina = await rowOf("nina@example.com");
      expect(within(nina).getByText("Set up")).toBeTruthy();
      expect(within(nina).getByTitle(RESET)).toBeTruthy();
      const omar = await rowOf("omar@example.com");
      expect(within(omar).getByText("Not set up")).toBeTruthy();
      expect(within(omar).queryByTitle(RESET)).toBeNull();
      const own = await rowOf("root@example.com");
      expect(within(own).getByText("Set up")).toBeTruthy();
      expect(within(own).queryByTitle(RESET)).toBeNull();
      // Nothing else about a user's two-step sign-in is shown.
      expect(document.body.textContent).not.toMatch(/recovery code|remembered/i);
    });

    it("resets only after the confirmation, and the row then says that no authenticator is set up", async () => {
      const { api } = wiki();
      const reset = vi.spyOn(api.users, "resetAuthenticator");
      const ninasId = api.state.users.find((u) => u.email === "nina@example.com")!.id;

      renderWithApi(<AdminUsersPage />, api);
      fireEvent.click(within(await rowOf("nina@example.com")).getByTitle(RESET));
      const prompt = await screen.findByRole("dialog", { name: "Reset authenticator?" });
      expect(within(prompt).getByText(/Nina \(nina@example\.com\)/)).toBeTruthy();
      fireEvent.click(within(prompt).getByRole("button", { name: "Cancel" }));

      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      expect(reset).not.toHaveBeenCalled();

      fireEvent.click(within(await rowOf("nina@example.com")).getByTitle(RESET));
      fireEvent.click(
        within(await screen.findByRole("dialog", { name: "Reset authenticator?" })).getByRole("button", { name: RESET })
      );

      await waitFor(async () => expect(within(await rowOf("nina@example.com")).getByText("Not set up")).toBeTruthy());
      expect(reset.mock.calls).toEqual([[ninasId]]);
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(within(await rowOf("nina@example.com")).queryByTitle(RESET)).toBeNull();
    });

    it("shows why the reset was refused and keeps the prompt open", async () => {
      const { api } = wiki();
      // Nina turned her authenticator off after the list was loaded.
      const nina = api.state.users.find((u) => u.email === "nina@example.com")!;

      renderWithApi(<AdminUsersPage />, api);
      fireEvent.click(within(await rowOf("nina@example.com")).getByTitle(RESET));
      nina.has_authenticator = false;
      const prompt = await screen.findByRole("dialog", { name: "Reset authenticator?" });
      fireEvent.click(within(prompt).getByRole("button", { name: RESET }));

      expect(await within(prompt).findByText("This user has no authenticator set up.")).toBeTruthy();
    });
  });

  describe("inviting", () => {
    async function openInviteDialog() {
      await screen.findByText("root@example.com");
      fireEvent.click(screen.getByRole("button", { name: /invite$/i }));
    }

    const sendInvitation = () => fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

    it("the invite dialog sends the address with the global role user unless another is chosen", async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
      const create = vi.spyOn(api.invitations, "create");

      renderWithApi(<AdminUsersPage />, api);
      await openInviteDialog();
      expect(screen.queryByLabelText("Password")).toBeNull();
      fireEvent.change(screen.getByLabelText("Email"), { target: { value: " new@example.com " } });
      sendInvitation();

      await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
      expect(create.mock.calls[0][0]).toEqual({ email: "new@example.com", role: "user" });
    });

    it("a system administrator can choose the global role admin for the invited person", async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
      const create = vi.spyOn(api.invitations, "create");

      renderWithApi(<AdminUsersPage />, api);
      await openInviteDialog();
      fireEvent.change(screen.getByLabelText("Email"), { target: { value: "peer@example.com" } });
      fireEvent.change(screen.getByLabelText("Global role"), { target: { value: "admin" } });
      sendInvitation();

      await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
      expect(create.mock.calls[0][0]).toEqual({ email: "peer@example.com", role: "admin" });
    });

    it("says the invitation was sent, shows no link, and adds nobody to the users", async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator() });

      renderWithApi(<AdminUsersPage />, api);
      await openInviteDialog();
      fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new@example.com" } });
      sendInvitation();

      expect(await screen.findByText("Invitation sent to new@example.com.")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Send invitation" })).toBeNull();
      // Still one user: the invited address is listed as an invitation, not as a user.
      expect(screen.getAllByTitle("Edit user")).toHaveLength(1);
      expect(document.body.textContent).not.toMatch(/token|https?:/i);
    });

    it("shows that the email could not be sent and keeps the dialog open", async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
      api.invitations.create = async () => {
        throw new ApiError("The invitation email could not be sent, so nobody was invited", 502);
      };

      renderWithApi(<AdminUsersPage />, api);
      await openInviteDialog();
      fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new@example.com" } });
      sendInvitation();

      expect(await screen.findByText("The invitation email could not be sent, so nobody was invited")).toBeTruthy();
      expect(screen.getByRole("button", { name: "Send invitation" })).toBeTruthy();
      expect(screen.queryByText(/invitation sent/i)).toBeNull();
    });

    it("shows the refusal for an address that is already a user", async () => {
      const { api } = signedInFakeApi({
        currentUser: systemAdministrator(),
        users: [fakeUser({ email: "ann@example.com", full_name: "Ann" })],
      });

      renderWithApi(<AdminUsersPage />, api);
      await openInviteDialog();
      fireEvent.change(screen.getByLabelText("Email"), { target: { value: "Ann@Example.com" } });
      sendInvitation();

      expect(await screen.findByText("A user with this email address already exists")).toBeTruthy();
    });

    describe("the address of a deactivated user", () => {
      const withDeactivatedUser = () =>
        signedInFakeApi({
          currentUser: systemAdministrator(),
          users: [fakeUser({ email: "gone@example.com", full_name: "Gone Person", role: "admin", is_active: false })],
        });

      async function inviteDeactivatedUser(address = "gone@example.com") {
        await openInviteDialog();
        fireEvent.change(screen.getByLabelText("Email"), { target: { value: address } });
        sendInvitation();
        return screen.findByRole("dialog", { name: "Reactivate user?" });
      }

      const rowOf = (email: string) => screen.getAllByText(email).map((el) => el.closest("tr")).find(Boolean)!;

      it("asks whether to reactivate the user, naming them, instead of inviting", async () => {
        const { api } = withDeactivatedUser();

        renderWithApi(<AdminUsersPage />, api);
        // The address matches without regard to letter case.
        const prompt = await inviteDeactivatedUser("Gone@Example.COM");

        expect(within(prompt).getByText(/Gone Person \(gone@example\.com\)/)).toBeTruthy();
        expect(within(prompt).getByText(/reactivate them instead\?/i)).toBeTruthy();
        expect(screen.queryByRole("button", { name: "Send invitation" })).toBeNull();
        expect(screen.queryByText(/invitation sent/i)).toBeNull();
        expect(api.state.invitations).toEqual([]);
      });

      it("confirming reactivates the user through the update of the active state", async () => {
        const { api } = withDeactivatedUser();
        const update = vi.spyOn(api.users, "update");
        const gone = api.state.users.find((u) => u.email === "gone@example.com")!;

        renderWithApi(<AdminUsersPage />, api);
        const prompt = await inviteDeactivatedUser();
        expect(within(rowOf("gone@example.com")).getByText("Inactive")).toBeTruthy();
        fireEvent.click(within(prompt).getByRole("button", { name: "Reactivate" }));

        await waitFor(() => expect(within(rowOf("gone@example.com")).getByText("Active")).toBeTruthy());
        expect(update.mock.calls).toEqual([[gone.id, { is_active: true }]]);
        expect(screen.queryByRole("dialog")).toBeNull();
        // The global role they had is untouched, and nobody was invited.
        expect(within(rowOf("gone@example.com")).getByText("Admin")).toBeTruthy();
        expect(api.state.invitations).toEqual([]);
      });

      it("declining leaves the user deactivated and creates nothing", async () => {
        const { api } = withDeactivatedUser();
        const update = vi.spyOn(api.users, "update");

        renderWithApi(<AdminUsersPage />, api);
        const prompt = await inviteDeactivatedUser();
        fireEvent.click(within(prompt).getByRole("button", { name: "Cancel" }));

        await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
        expect(update).not.toHaveBeenCalled();
        expect(within(rowOf("gone@example.com")).getByText("Inactive")).toBeTruthy();
        expect(api.state.users.find((u) => u.email === "gone@example.com")!.is_active).toBe(false);
        expect(api.state.invitations).toEqual([]);
      });

      it("shows why reactivating failed and keeps the prompt open", async () => {
        const { api } = withDeactivatedUser();
        api.users.update = async () => {
          throw new ApiError("User not found", 404);
        };

        renderWithApi(<AdminUsersPage />, api);
        const prompt = await inviteDeactivatedUser();
        fireEvent.click(within(prompt).getByRole("button", { name: "Reactivate" }));

        expect(await within(prompt).findByText("User not found")).toBeTruthy();
        expect(within(rowOf("gone@example.com")).getByText("Inactive")).toBeTruthy();
      });
    });
  });
});
