import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { LockoutSection } from "./lockout-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const COUNT = "Failed sign-ins in a row that start a lockout";
const WINDOW = "Counted within";
const LENGTH = "A lockout lasts";
const LINKS = "Unlock links per lockout";
const input = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("LockoutSection", () => {
  it("shows the lockout in force and saves another", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<LockoutSection />, api);

    const shown = [];
    for (const label of [COUNT, WINDOW, LENGTH, LINKS]) shown.push((await input(label)).value);
    expect(shown).toEqual(["5", "15", "15", "3"]);
    fireEvent.change(await input(COUNT), { target: { value: "3" } });
    fireEvent.change(await input(LENGTH), { target: { value: "30" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. 3 failed sign-ins in 15 minutes close sign-in for 30 minutes, with up to 3 unlock links."
    );
    expect(api.state.lockout).toEqual({
      failed_sign_ins: 3,
      window_minutes: 15,
      lockout_minutes: 30,
      unlock_links_per_lockout: 3,
    });
  });

  it("says each number's unit after its box, and its bounds where they are stated", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<LockoutSection />, api);

    const about = (field: HTMLInputElement) =>
      field
        .getAttribute("aria-describedby")!
        .split(" ")
        .map((id) => document.getElementById(id)!.textContent);
    expect(about(await input(COUNT))).toEqual(["sign-ins", "3 to 20"]);
    expect(about(await input(WINDOW))).toEqual(["minutes"]);
  });

  it("shows the server's sentence when it refuses a value, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The failed sign-ins for a lockout must be a whole number from 3 to 20.";
    api.refuse("lockout.set", new ApiError(sentence, 422));
    renderWithApi(<LockoutSection />, api);

    fireEvent.change(await input(COUNT), { target: { value: "2" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.lockout.failed_sign_ins).toBe(5);
  });
});
