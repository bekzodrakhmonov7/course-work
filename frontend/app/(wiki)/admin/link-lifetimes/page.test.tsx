import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import LinkLifetimesPage from "./page";

// The page only redirects through the router; nothing here navigates.
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

const INVITATION = "Hours an invitation link works";
const RESET = "Hours a password reset link works";
const input = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("LinkLifetimesPage", () => {
  it("shows 72 hours and one hour until set and saves others", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<LinkLifetimesPage />, api);

    const invitation = await input(INVITATION);
    const reset = await input(RESET);
    expect([invitation.value, reset.value]).toEqual(["72", "1"]);
    fireEvent.change(invitation, { target: { value: "24" } });
    fireEvent.change(reset, { target: { value: "3" } });
    save();

    expect(
      await screen.findByText("A link sent from now on works for 24 hours if it invites, for 3 hours if it resets a password.")
    ).toBeTruthy();
    expect(api.state.linkLifetimes).toEqual({ invitation_hours: 24, reset_link_hours: 3 });
  });

  it("refuses hours outside their bounds or empty, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<LinkLifetimesPage />, api);

    for (const typed of ["0", "721", "1.5", ""]) {
      fireEvent.change(await input(INVITATION), { target: { value: typed } });
      save();
      expect(await screen.findByText("Enter a whole number of hours from 1 to 720 for an invitation link.")).toBeTruthy();
    }
    fireEvent.change(await input(INVITATION), { target: { value: "72" } });
    fireEvent.change(await input(RESET), { target: { value: "25" } });
    save();
    expect(await screen.findByText("Enter a whole number of hours from 1 to 24 for a reset link.")).toBeTruthy();
    expect(api.state.linkLifetimes).toEqual({ invitation_hours: 72, reset_link_hours: 1 });
  });

  it("sends anyone but a system administrator to the dashboard", async () => {
    const { api } = signedInFakeApi({ currentUser: fakeUser({ role: "user" }) });
    renderWithApi(<LinkLifetimesPage />, api);

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(screen.queryByLabelText(INVITATION)).toBeNull();
  });
});
