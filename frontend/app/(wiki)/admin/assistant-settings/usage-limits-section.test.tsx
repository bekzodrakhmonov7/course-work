import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { UsageLimitsSection } from "./usage-limits-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const field = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("UsageLimitsSection", () => {
  it("shows the questions per minute, the daily token quota and the daily token budget, and saves a change", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<UsageLimitsSection />, api);

    expect((await field("Questions a person may ask")).value).toBe("20");
    expect((await field("Tokens a person may use")).value).toBe("200000");
    expect((await field("Tokens a hub may use")).value).toBe("2000000");

    fireEvent.change(await field("Tokens a hub may use"), { target: { value: "500000" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. A person may ask 20 questions a minute and use 200000 tokens a day; a hub may use 500000 tokens a day."
    );
    expect(api.state.usageLimits).toEqual({
      questions_per_minute: 20,
      user_daily_tokens: 200000,
      hub_daily_tokens: 500000,
    });
  });

  it("sends a value as typed, and shows the server's sentence when it refuses it", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The questions per minute must be a whole number from 1 to 600.";
    api.refuse("usageLimits.set", new ApiError(sentence, 422));
    renderWithApi(<UsageLimitsSection />, api);

    fireEvent.change(await field("Questions a person may ask"), { target: { value: "0" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.usageLimits.questions_per_minute).toBe(20);
  });
});
