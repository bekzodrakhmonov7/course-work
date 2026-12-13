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

const IDLE = "Signed out when unused for";
const LIFETIME = "Signed out at the latest after";
const input = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
/** What the card's footer says, the only `role="status"` of a section shown alone. */
const footer = () => screen.getByRole("status").textContent;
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

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(footer()).toBe("Saved. Every session ends after 15 minutes unused or 8 hours after sign-in.");
    expect(api.state.sessionTimes).toEqual({ idle_minutes: 15, lifetime_hours: 8 });
  });

  it("says what is in effect, and offers Discard and Save only once a value is changed", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<SessionsSection />, api);

    const idle = await input(IDLE);
    expect(footer()).toBe("In effect: Every session ends after 30 minutes unused or 12 hours after sign-in.");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Discard" })).toBeNull();

    fireEvent.change(idle, { target: { value: "1" } });

    expect(footer()).toBe("After saving: Every session ends after 1 minute unused or 12 hours after sign-in.");
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Discard" })).toBeTruthy();
  });

  it("puts back the times in force on Discard, and saves nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<SessionsSection />, api);

    const idle = await input(IDLE);
    fireEvent.change(idle, { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));

    expect(idle.value).toBe("30");
    expect(footer()).toBe("In effect: Every session ends after 30 minutes unused or 12 hours after sign-in.");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(api.state.sessionTimes).toEqual({ idle_minutes: 30, lifetime_hours: 12 });
  });

  it("offers a value that is no number to save without wording it", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<SessionsSection />, api);

    fireEvent.change(await input(IDLE), { target: { value: "" } });

    expect(footer()?.trim()).toBe("Unsaved changes.");
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
  });

  it("shows the server's sentence when it refuses the times, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The hours a session lasts must be a whole number from 1 to 168.";
    api.refuse("sessionTimes.set", new ApiError(sentence, 422));
    renderWithApi(<SessionsSection />, api);

    fireEvent.change(await input(LIFETIME), { target: { value: "169" } });
    save();

    expect((await screen.findByRole("alert")).textContent).toContain(sentence);
    expect(footer()).toBe("After saving: Every session ends after 30 minutes unused or 169 hours after sign-in.");
    expect(api.state.sessionTimes).toEqual({ idle_minutes: 30, lifetime_hours: 12 });

    // Discard takes the refusal away with the value refused.
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
