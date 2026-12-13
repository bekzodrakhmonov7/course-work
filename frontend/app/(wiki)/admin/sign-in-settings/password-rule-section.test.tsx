import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { PasswordRuleSection } from "./password-rule-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const SHORTEST = "Shortest password";
const LONGEST = "Longest password";
const input = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("PasswordRuleSection", () => {
  it("shows the lengths in force and saves others", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<PasswordRuleSection />, api);

    expect([(await input(SHORTEST)).value, (await input(LONGEST)).value]).toEqual(["12", "128"]);
    fireEvent.change(await input(SHORTEST), { target: { value: "16" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. A password set from now on is 16 to 128 characters long. One set before still signs in."
    );
    expect(api.state.passwordRule).toEqual({ shortest: 16, longest: 128 });
  });

  it("shows the server's sentence when it refuses a length, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The shortest password must be a whole number from 8 to 64.";
    api.refuse("passwordRule.set", new ApiError(sentence, 422));
    renderWithApi(<PasswordRuleSection />, api);

    fireEvent.change(await input(SHORTEST), { target: { value: "7" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.passwordRule).toEqual({ shortest: 12, longest: 128 });
  });
});
