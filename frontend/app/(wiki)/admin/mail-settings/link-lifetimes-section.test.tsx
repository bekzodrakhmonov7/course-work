import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { LinkLifetimesSection } from "./link-lifetimes-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const INVITATION = "An invitation link works for";
const RESET = "A password reset link works for";
const input = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("LinkLifetimesSection", () => {
  it("shows 72 hours and one hour until set and saves others", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<LinkLifetimesSection />, api);

    const invitation = await input(INVITATION);
    const reset = await input(RESET);
    expect([invitation.value, reset.value]).toEqual(["72", "1"]);
    expect(screen.getByRole("status").textContent).toBe(
      "In effect: An invitation link works for 72 hours, a password reset link for 1 hour."
    );
    fireEvent.change(invitation, { target: { value: "24" } });
    fireEvent.change(reset, { target: { value: "3" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. An invitation link works for 24 hours, a password reset link for 3 hours."
    );
    expect(api.state.linkLifetimes).toEqual({ invitation_hours: 24, reset_link_hours: 3 });
  });

  it("sends the hours as typed, and shows the server's sentence when it refuses them", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The hours an invitation link works must be a whole number from 1 to 720.";
    api.refuse("linkLifetimes.set", new ApiError(sentence, 422));
    const set = vi.spyOn(api.linkLifetimes, "set");
    renderWithApi(<LinkLifetimesSection />, api);

    fireEvent.change(await input(INVITATION), { target: { value: "721" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(set).toHaveBeenCalledWith({ invitation_hours: 721, reset_link_hours: 1 });
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.linkLifetimes).toEqual({ invitation_hours: 72, reset_link_hours: 1 });
  });
});
