import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import TwoStepSignInSettingsPage from "./page";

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

const systemAdministrator = (has_authenticator: boolean) =>
  fakeUser({ email: "root@example.com", role: "admin", has_authenticator });

const requirement = async () =>
  (await screen.findByLabelText("Two-step sign-in requirement")) as HTMLSelectElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));

describe("TwoStepSignInSettingsPage", () => {
  it("shows the requirement as it is", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(true), requirement: "required" });
    renderWithApi(<TwoStepSignInSettingsPage />, api);

    expect((await requirement()).value).toBe("required");
  });

  it("changes the requirement to required and back to optional", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(true) });
    renderWithApi(<TwoStepSignInSettingsPage />, api);

    const select = await requirement();
    expect(select.value).toBe("optional");
    fireEvent.change(select, { target: { value: "required" } });
    save();

    expect(await screen.findByText("Two-step sign-in is now required of every user.")).toBeTruthy();
    expect(api.state.requirement).toBe("required");

    fireEvent.change(select, { target: { value: "optional" } });
    save();

    expect(await screen.findByText("Two-step sign-in is now optional.")).toBeTruthy();
    expect(api.state.requirement).toBe("optional");
  });

  it("shows the refusal to a system administrator without an authenticator, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(false) });
    renderWithApi(<TwoStepSignInSettingsPage />, api);

    fireEvent.change(await requirement(), { target: { value: "required" } });
    save();

    expect(
      await screen.findByText("Set up your own authenticator before requiring two-step sign-in of everyone.")
    ).toBeTruthy();
    expect(api.state.requirement).toBe("optional");
  });

  it("sends anyone but a system administrator away and loads nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: fakeUser({ email: "nina@example.com" }) });
    const settings = vi.spyOn(api.twoStepSignIn, "settings");
    renderWithApi(<TwoStepSignInSettingsPage />, api);

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(settings).not.toHaveBeenCalled();
  });
});
