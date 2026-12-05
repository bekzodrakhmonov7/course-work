import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { fakeUser } from "@/lib/api/fake";
import { ApiError } from "@/lib/api/errors";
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
    api.refuse(
      "twoStepSignIn.changeSettings",
      new ApiError("Set up your own authenticator before requiring two-step sign-in of everyone.", 409, undefined, {
        code: "no_authenticator",
      })
    );
    renderWithApi(<TwoStepSignInSettingsPage />, api);

    fireEvent.change(await requirement(), { target: { value: "required" } });
    save();

    expect(
      await screen.findByText("Set up your own authenticator before requiring two-step sign-in of everyone.")
    ).toBeTruthy();
    expect(api.state.requirement).toBe("optional");
  });

  describe("the period of remembered browsers", () => {
    const REMEMBER = "Let users have a browser remembered";
    const DAYS = "Days a browser is remembered";
    const remember = async () => (await screen.findByLabelText(REMEMBER)) as HTMLInputElement;
    const days = () => screen.getByLabelText(DAYS) as HTMLInputElement;

    it("shows the period as it is, and no period while remembering is switched off", async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator(true), rememberedBrowserDays: 14 });
      const { unmount } = renderWithApi(<TwoStepSignInSettingsPage />, api);

      expect((await remember()).checked).toBe(true);
      expect(days().value).toBe("14");

      unmount();
      api.state.rememberedBrowserDays = null;
      renderWithApi(<TwoStepSignInSettingsPage />, api);

      expect((await remember()).checked).toBe(false);
      expect(screen.queryByLabelText(DAYS)).toBeNull();
    });

    it("changes the period, and leaves the requirement as it is", async () => {
      // One without an authenticator: sending the requirement along would be refused.
      const { api } = signedInFakeApi({ currentUser: systemAdministrator(false), requirement: "required" });
      renderWithApi(<TwoStepSignInSettingsPage />, api);

      await remember();
      expect(days().value).toBe("7");
      fireEvent.change(days(), { target: { value: "3" } });
      save();

      expect(await screen.findByText("A browser is now remembered for 3 days.")).toBeTruthy();
      expect(api.state.rememberedBrowserDays).toBe(3);
      expect(api.state.requirement).toBe("required");
      expect(screen.queryByText(/Two-step sign-in is now/)).toBeNull();
    });

    it("switches remembering off and on again", async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator(true) });
      renderWithApi(<TwoStepSignInSettingsPage />, api);

      fireEvent.click(await remember());
      expect(screen.queryByLabelText(DAYS)).toBeNull();
      save();

      expect(await screen.findByText("Browsers are no longer remembered: a code is asked at every sign-in.")).toBeTruthy();
      expect(api.state.rememberedBrowserDays).toBeNull();

      fireEvent.click(await remember());
      fireEvent.change(days(), { target: { value: "1" } });
      save();

      expect(await screen.findByText("A browser is now remembered for 1 day.")).toBeTruthy();
      expect(api.state.rememberedBrowserDays).toBe(1);
    });

    it.each(["0", "31", "2.5", ""])("refuses %j days before anything is sent", async (typed) => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator(true) });
      const changeSettings = vi.spyOn(api.twoStepSignIn, "changeSettings");
      renderWithApi(<TwoStepSignInSettingsPage />, api);

      await remember();
      fireEvent.change(days(), { target: { value: typed } });
      save();

      expect(await screen.findByText("Enter a whole number of days from 1 to 30.")).toBeTruthy();
      expect(changeSettings).not.toHaveBeenCalled();
      expect(api.state.rememberedBrowserDays).toBe(7);
    });
  });

  it("sends anyone but a system administrator away and loads nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: fakeUser({ email: "nina@example.com" }) });
    const settings = vi.spyOn(api.twoStepSignIn, "settings");
    renderWithApi(<TwoStepSignInSettingsPage />, api);

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(settings).not.toHaveBeenCalled();
  });
});
