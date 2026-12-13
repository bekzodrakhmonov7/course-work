import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { SessionsSection } from "./sessions-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const IDLE = "Minutes a session lasts unused";
const LIFETIME = "Hours a session lasts at most";
const input = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("SessionsSection", () => {
  it("shows 30 minutes and 12 hours until set and saves others", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<SessionsSection />, api);

    const idle = await input(IDLE);
    const lifetime = await input(LIFETIME);
    expect([idle.value, lifetime.value]).toEqual(["30", "12"]);
    fireEvent.change(idle, { target: { value: "15" } });
    fireEvent.change(lifetime, { target: { value: "8" } });
    save();

    expect(
      await screen.findByText("Every session, those open included, now ends after 15 minutes unused or 8 hours after sign-in.")
    ).toBeTruthy();
    expect(api.state.sessionTimes).toEqual({ idle_minutes: 15, lifetime_hours: 8 });
  });

  it("shows the server's sentence when it refuses the times, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The hours a session lasts must be a whole number from 1 to 168.";
    api.refuse("sessionTimes.set", new ApiError(sentence, 422));
    renderWithApi(<SessionsSection />, api);

    fireEvent.change(await input(LIFETIME), { target: { value: "169" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
    expect(api.state.sessionTimes).toEqual({ idle_minutes: 30, lifetime_hours: 12 });
  });
});
