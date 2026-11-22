import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import PeriodOfRestoringPage from "./page";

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

const DAYS = "Days a deleted page can be restored";
const KEPT = "Days a question record is kept";
const days = async () => (await screen.findByLabelText(DAYS)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("PeriodOfRestoringPage", () => {
  it("shows the period of restoring and saves another", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<PeriodOfRestoringPage />, api);

    const input = await days();
    expect(input.value).toBe("30");
    fireEvent.change(input, { target: { value: "90" } });
    save();

    expect(await screen.findByText("A page deleted from now on can be restored for 90 days.")).toBeTruthy();
    expect(api.state.restorableDays).toBe(90);
  });

  it("refuses a period outside 1 to 365 days or an empty one, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<PeriodOfRestoringPage />, api);

    for (const typed of ["0", "366", ""]) {
      fireEvent.change(await days(), { target: { value: typed } });
      save();

      expect(await screen.findByText("Enter a whole number of days from 1 to 365.")).toBeTruthy();
    }
    expect(api.state.restorableDays).toBe(30);
  });

  it("shows for how many days a question record is kept and saves another, refusing one outside 1 to 3650", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<PeriodOfRestoringPage />, api);
    const input = (await screen.findByLabelText(KEPT)) as HTMLInputElement;
    const saveKept = () => fireEvent.click(screen.getByRole("button", { name: "Save the period of question records" }));
    expect(input.value).toBe("365");

    fireEvent.change(input, { target: { value: "3651" } });
    saveKept();
    expect(await screen.findByText("Enter a whole number of days from 1 to 3650.")).toBeTruthy();
    expect(api.state.questionRecordsKeptDays).toBe(365);

    fireEvent.change(input, { target: { value: "730" } });
    saveKept();
    expect(await screen.findByText("The record of a question asked from now on is kept for 730 days.")).toBeTruthy();
    expect(api.state.questionRecordsKeptDays).toBe(730);
    expect(api.state.restorableDays).toBe(30);
  });

  it("sends a user who is not a system administrator away", async () => {
    const { api } = signedInFakeApi({ currentUser: fakeUser({ role: "user" }) });
    renderWithApi(<PeriodOfRestoringPage />, api);

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(screen.queryByLabelText(DAYS)).toBeNull();
  });
});
