import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { PeriodOfRestoringSection } from "./period-of-restoring-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const DAYS = "A deleted page can be restored for";
const days = async () => (await screen.findByLabelText(DAYS)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("PeriodOfRestoringSection", () => {
  it("shows the period of restoring and saves another", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<PeriodOfRestoringSection />, api);

    const input = await days();
    expect(input.value).toBe("30");
    expect(screen.getByRole("status").textContent).toBe(
      "In effect: A page deleted from now on can be restored for 30 days."
    );
    fireEvent.change(input, { target: { value: "90" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe("Saved. A page deleted from now on can be restored for 90 days.");
    expect(api.state.restorableDays).toBe(90);
  });

  it("sends the period as typed, and shows the server's sentence when it refuses it", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The days a deleted page can be restored must be a whole number from 1 to 365.";
    api.refuse("periodOfRestoring.set", new ApiError(sentence, 422));
    const set = vi.spyOn(api.periodOfRestoring, "set");
    renderWithApi(<PeriodOfRestoringSection />, api);

    fireEvent.change(await days(), { target: { value: "366" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(set).toHaveBeenCalledWith(366);
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.restorableDays).toBe(30);
  });
});
