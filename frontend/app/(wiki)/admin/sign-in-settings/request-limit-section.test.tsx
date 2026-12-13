import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { RequestLimitSection } from "./request-limit-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const PER_MINUTE = "Requests per network address";
const input = async () => (await screen.findByLabelText(PER_MINUTE)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("RequestLimitSection", () => {
  it("shows the limit in force and saves another", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<RequestLimitSection />, api);

    expect((await input()).value).toBe("100");
    fireEvent.change(await input(), { target: { value: "300" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe("Saved. One network address may send 300 requests a minute.");
    expect(api.state.requestLimit).toEqual({ per_minute: 300 });
  });

  it("shows the server's sentence when it refuses the limit, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The requests per minute from one address must be a whole number from 10 to 10000.";
    api.refuse("requestLimit.set", new ApiError(sentence, 422));
    renderWithApi(<RequestLimitSection />, api);

    fireEvent.change(await input(), { target: { value: "9" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(api.state.requestLimit).toEqual({ per_minute: 100 });
  });
});
