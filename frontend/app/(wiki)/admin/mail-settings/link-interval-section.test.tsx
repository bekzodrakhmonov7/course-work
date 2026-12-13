import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { LinkIntervalSection } from "./link-interval-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const MINUTES = "Wait between two emailed links";
const input = async () => (await screen.findByLabelText(MINUTES)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("LinkIntervalSection", () => {
  it("shows the interval in force and saves another", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<LinkIntervalSection />, api);

    expect((await input()).value).toBe("1");
    fireEvent.change(await input(), { target: { value: "10" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. A user is emailed another reset or unlock link after 10 minutes at the earliest."
    );
    expect(api.state.linkInterval).toEqual({ minutes: 10 });
  });

  it("shows the server's sentence when it refuses the interval, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The minutes between two emailed links must be a whole number from 1 to 60.";
    api.refuse("linkInterval.set", new ApiError(sentence, 422));
    renderWithApi(<LinkIntervalSection />, api);

    fireEvent.change(await input(), { target: { value: "61" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(api.state.linkInterval).toEqual({ minutes: 1 });
  });
});
