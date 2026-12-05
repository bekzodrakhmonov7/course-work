import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { fakeInvitation, fakeUser } from "@/lib/api/fake";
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

const HOUR = 60 * 60 * 1000;
const fromNow = (hours: number) => new Date(Date.now() + hours * HOUR).toISOString();

const colleague = { id: "user-colleague", email: "colleague@example.com", full_name: "Former Colleague" };

/** A system administrator's users page with one pending and one expired invitation. */
function withInvitations() {
  return signedInFakeApi({
    currentUser: systemAdministrator(),
    invitations: [
      fakeInvitation({
        email: "late@example.com",
        role: "user",
        expires_at: fromNow(-5),
        expired: true,
        invited_by: colleague,
      }),
      fakeInvitation({ email: "waiting@example.com", role: "admin", expires_at: fromNow(40), invited_by: colleague }),
    ],
  });
}

const invitationList = () => screen.findByRole("region", { name: "Invitations" });

async function invitationRow(email: string) {
  return (await within(await invitationList()).findByText(email)).closest("tr")!;
}

describe("the invitation list on the users page", () => {
  it("shows each invitation's address, global role, sender and expiry", async () => {
    const { api } = withInvitations();
    const [late, waiting] = api.state.invitations;

    renderWithApi(<AdminUsersPage />, api);

    const row = await invitationRow("waiting@example.com");
    expect(within(row).getByText("Admin")).toBeTruthy();
    expect(within(row).getByText("Former Colleague")).toBeTruthy();
    expect(row.querySelector("time")!.getAttribute("datetime")).toBe(waiting.expires_at);
    const lateRow = await invitationRow("late@example.com");
    expect(within(lateRow).getByText("User")).toBeTruthy();
    expect(lateRow.querySelector("time")!.getAttribute("datetime")).toBe(late.expires_at);
  });

  it("tells an expired invitation from a pending one", async () => {
    const { api } = withInvitations();

    renderWithApi(<AdminUsersPage />, api);

    const pending = await invitationRow("waiting@example.com");
    expect(within(pending).getByText("Pending")).toBeTruthy();
    expect(within(pending).queryByText("Expired")).toBeNull();
    const expired = await invitationRow("late@example.com");
    expect(within(expired).getByText("Expired")).toBeTruthy();
    expect(within(expired).queryByText("Pending")).toBeNull();
  });

  it("offers to send again and to revoke on every invitation, expired or not", async () => {
    const { api } = withInvitations();

    renderWithApi(<AdminUsersPage />, api);

    for (const email of ["waiting@example.com", "late@example.com"]) {
      const row = await invitationRow(email);
      expect(within(row).getByRole("button", { name: "Send again" })).toBeTruthy();
      expect(within(row).getByRole("button", { name: "Revoke" })).toBeTruthy();
    }
  });

  it("leaves out accepted and revoked invitations, and is absent when nothing is waiting", async () => {
    const { api } = signedInFakeApi({
      currentUser: systemAdministrator(),
      invitations: [
        fakeInvitation({ email: "joined@example.com", status: "accepted" }),
        fakeInvitation({ email: "withdrawn@example.com", status: "revoked" }),
      ],
    });

    renderWithApi(<AdminUsersPage />, api);
    await screen.findByText("root@example.com");

    await waitFor(() => expect(screen.queryByRole("region", { name: "Invitations" })).toBeNull());
    expect(screen.queryByText("joined@example.com")).toBeNull();
    expect(screen.queryByText("withdrawn@example.com")).toBeNull();
  });

  it("an invited address is not among the users", async () => {
    const { api } = withInvitations();

    renderWithApi(<AdminUsersPage />, api);
    await invitationRow("waiting@example.com");

    expect(screen.getAllByTitle("Edit user")).toHaveLength(1);
  });

  it("sending again asks the API for a new link and says the earlier one no longer works", async () => {
    const { api } = withInvitations();
    const resend = vi.spyOn(api.invitations, "resend");
    const late = api.state.invitations[0];

    renderWithApi(<AdminUsersPage />, api);
    fireEvent.click(within(await invitationRow("late@example.com")).getByRole("button", { name: "Send again" }));

    expect(
      await screen.findByText("Invitation sent again to late@example.com. The link sent before no longer works.")
    ).toBeTruthy();
    expect(resend.mock.calls).toEqual([[late.id]]);
    // The lifetime started anew, so the invitation is pending again and names who sent it last.
    const row = await invitationRow("late@example.com");
    await waitFor(() => expect(within(row).getByText("Pending")).toBeTruthy());
    expect(within(row).getByText("Root")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/token|https?:/i);
  });

  it("shows that the email of a resend could not be sent and leaves the invitation as it was", async () => {
    const { api } = withInvitations();
    api.invitations.resend = async () => {
      throw new ApiError("The invitation email could not be sent, so the invitation is as it was before", 502);
    };

    renderWithApi(<AdminUsersPage />, api);
    fireEvent.click(within(await invitationRow("late@example.com")).getByRole("button", { name: "Send again" }));

    expect(
      await screen.findByText("The invitation email could not be sent, so the invitation is as it was before")
    ).toBeTruthy();
    expect(screen.queryByText(/sent again/i)).toBeNull();
    expect(within(await invitationRow("late@example.com")).getByText("Expired")).toBeTruthy();
  });

  it("revoking takes the invitation out of the list", async () => {
    const { api } = withInvitations();
    const revoke = vi.spyOn(api.invitations, "revoke");
    const waiting = api.state.invitations[1];

    renderWithApi(<AdminUsersPage />, api);
    fireEvent.click(within(await invitationRow("waiting@example.com")).getByRole("button", { name: "Revoke" }));

    expect(await screen.findByText("Invitation to waiting@example.com revoked. Its link no longer works.")).toBeTruthy();
    expect(revoke.mock.calls).toEqual([[waiting.id]]);
    await waitFor(() => expect(screen.queryByText("waiting@example.com")).toBeNull());
    expect(await invitationRow("late@example.com")).toBeTruthy();
  });

  it("shows why revoking failed and keeps the invitation in the list", async () => {
    const { api } = withInvitations();
    api.invitations.revoke = async () => {
      throw new ApiError("This invitation does not exist or is no longer pending", 404);
    };

    renderWithApi(<AdminUsersPage />, api);
    fireEvent.click(within(await invitationRow("waiting@example.com")).getByRole("button", { name: "Revoke" }));

    expect(await screen.findByText("This invitation does not exist or is no longer pending")).toBeTruthy();
    expect(await invitationRow("waiting@example.com")).toBeTruthy();
  });

  it("shows an error when the invitations cannot be loaded, and the users all the same", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    api.invitations.list = async () => {
      throw new ApiError("Service unavailable", 503);
    };

    renderWithApi(<AdminUsersPage />, api);

    expect(await within(await invitationList()).findByText("Service unavailable")).toBeTruthy();
    expect(screen.getByText("root@example.com")).toBeTruthy();
  });

  it("an invitation sent from the invite dialog appears in the list", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });

    renderWithApi(<AdminUsersPage />, api);
    await screen.findByText("root@example.com");
    fireEvent.click(screen.getByRole("button", { name: /invite$/i }));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

    const row = await invitationRow("new@example.com");
    expect(within(row).getByText("Pending")).toBeTruthy();
    expect(within(row).getByText("Root")).toBeTruthy();
  });

  it("inviting an address that already has an invitation says to send it again, and after a revoke it can be invited", async () => {
    const { api } = withInvitations();
    api.refuse(
      "invitations.create",
      new ApiError("This email address already has an invitation. Send it again instead of inviting anew", 409)
    );

    renderWithApi(<AdminUsersPage />, api);
    await invitationRow("late@example.com");
    fireEvent.click(screen.getByRole("button", { name: /invite$/i }));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "Late@Example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

    expect(
      await screen.findByText("This email address already has an invitation. Send it again instead of inviting anew")
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(within(await invitationRow("late@example.com")).getByRole("button", { name: "Revoke" }));
    await screen.findByText(/late@example\.com revoked/);
    api.allow("invitations.create");
    fireEvent.click(screen.getByRole("button", { name: /invite$/i }));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "late@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByText("Invitation sent to late@example.com.")).toBeTruthy();
    expect(within(await invitationRow("late@example.com")).getByText("Pending")).toBeTruthy();
  });
});
