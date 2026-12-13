import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { QuestionRecordsSection } from "./question-records-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const KEPT = "A question record is kept for";
const kept = async () => (await screen.findByLabelText(KEPT)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("QuestionRecordsSection", () => {
  it("shows for how many days a question record is kept and saves another", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<QuestionRecordsSection />, api);

    const input = await kept();
    expect(input.value).toBe("365");
    fireEvent.change(input, { target: { value: "730" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. The record of a question asked from now on is kept for 730 days."
    );
    expect(api.state.questionRecordsKeptDays).toBe(730);
  });

  it("shows the server's sentence when it refuses the period, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The days a question record is kept must be a whole number from 1 to 3650.";
    api.refuse("questionRecordsPeriod.set", new ApiError(sentence, 422));
    renderWithApi(<QuestionRecordsSection />, api);

    fireEvent.change(await kept(), { target: { value: "3651" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.questionRecordsKeptDays).toBe(365);
  });
});
