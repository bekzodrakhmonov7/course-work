import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { fakeUser } from "@/lib/api/fake";
import { ApiError } from "@/lib/api/errors";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { TwoStepSignInSection } from "./two-step-sign-in-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const systemAdministrator = (has_authenticator: boolean) =>
  fakeUser({ email: "root@example.com", role: "admin", has_authenticator });

/** The radio button of a requirement, "Optional" or "Required", in the group named for the requirement. */
const requirement = async (name: string) =>
  within(await screen.findByRole("radiogroup", { name: "Two-step sign-in requirement" })).getByRole<HTMLInputElement>(
    "radio",
    { name }
  );
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
/** What the card's footer says, the only `role="status"` of the section shown alone. */
const footer = () => screen.getByRole("status").textContent;

describe("TwoStepSignInSection", () => {
  it("shows the requirement as it is", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(true), requirement: "required" });
    renderWithApi(<TwoStepSignInSection />, api);

    expect((await requirement("Required")).checked).toBe(true);
    expect((await requirement("Optional")).checked).toBe(false);
    expect(footer()).toBe(
      "In effect: Two-step sign-in is required of every user. A browser is remembered for 7 days."
    );
  });

  it("changes the requirement to required and back to optional", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(true) });
    renderWithApi(<TwoStepSignInSection />, api);

    expect((await requirement("Optional")).checked).toBe(true);
    fireEvent.click(await requirement("Required"));
    expect(footer()).toBe(
      "After saving: Two-step sign-in is required of every user. A browser is remembered for 7 days."
    );
    save();

    await waitFor(() =>
      expect(footer()).toBe("Saved. Two-step sign-in is required of every user. A browser is remembered for 7 days.")
    );
    expect(api.state.requirement).toBe("required");

    fireEvent.click(await requirement("Optional"));
    save();

    await waitFor(() => expect(footer()).toBe("Saved. Two-step sign-in is optional. A browser is remembered for 7 days."));
    expect(api.state.requirement).toBe("optional");
  });

  it("puts back the settings in force on Discard", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(true) });
    renderWithApi(<TwoStepSignInSection />, api);

    fireEvent.click(await requirement("Required"));
    fireEvent.click(screen.getByRole("switch", { name: "Let users have a browser remembered" }));
    expect(footer()).toBe(
      "After saving: Two-step sign-in is required of every user. Browsers are not remembered: a code is asked at every sign-in."
    );
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));

    expect((await requirement("Optional")).checked).toBe(true);
    expect(footer()).toBe("In effect: Two-step sign-in is optional. A browser is remembered for 7 days.");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(api.state.requirement).toBe("optional");
    expect(api.state.rememberedBrowserDays).toBe(7);
  });

  it("shows the refusal to a system administrator without an authenticator, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(false) });
    api.refuse(
      "twoStepSignIn.changeSettings",
      new ApiError("Set up your own authenticator before requiring two-step sign-in of everyone.", 409, undefined, {
        code: "no_authenticator",
      })
    );
    renderWithApi(<TwoStepSignInSection />, api);

    fireEvent.click(await requirement("Required"));
    save();

    expect(
      await screen.findByText("Set up your own authenticator before requiring two-step sign-in of everyone.")
    ).toBeTruthy();
    expect(api.state.requirement).toBe("optional");
  });

  describe("the period of remembered browsers", () => {
    const DAYS = "Remembered for";
    const remember = () => screen.findByRole("switch", { name: "Let users have a browser remembered" });
    const days = () => screen.getByLabelText(DAYS) as HTMLInputElement;

    it("shows the period as it is, and no period while remembering is switched off", async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator(true), rememberedBrowserDays: 14 });
      const { unmount } = renderWithApi(<TwoStepSignInSection />, api);

      expect((await remember()).getAttribute("aria-checked")).toBe("true");
      expect(days().value).toBe("14");

      unmount();
      api.state.rememberedBrowserDays = null;
      renderWithApi(<TwoStepSignInSection />, api);

      expect((await remember()).getAttribute("aria-checked")).toBe("false");
      expect(screen.queryByLabelText(DAYS)).toBeNull();
    });

    it("changes the period, and leaves the requirement as it is", async () => {
      // One without an authenticator: sending the requirement along would be refused.
      const { api } = signedInFakeApi({ currentUser: systemAdministrator(false), requirement: "required" });
      const changeSettings = vi.spyOn(api.twoStepSignIn, "changeSettings");
      renderWithApi(<TwoStepSignInSection />, api);

      await remember();
      expect(days().value).toBe("7");
      fireEvent.change(days(), { target: { value: "3" } });
      save();

      await waitFor(() =>
        expect(footer()).toBe("Saved. Two-step sign-in is required of every user. A browser is remembered for 3 days.")
      );
      expect(changeSettings).toHaveBeenCalledWith({ remembered_browser_days: 3 });
      expect(api.state.rememberedBrowserDays).toBe(3);
      expect(api.state.requirement).toBe("required");
    });

    it("switches remembering off and on again", async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator(true) });
      renderWithApi(<TwoStepSignInSection />, api);

      fireEvent.click(await remember());
      expect(screen.queryByLabelText(DAYS)).toBeNull();
      save();

      await waitFor(() =>
        expect(footer()).toBe(
          "Saved. Two-step sign-in is optional. Browsers are not remembered: a code is asked at every sign-in."
        )
      );
      expect(api.state.rememberedBrowserDays).toBeNull();

      fireEvent.click(await remember());
      fireEvent.change(days(), { target: { value: "1" } });
      save();

      await waitFor(() =>
        expect(footer()).toBe("Saved. Two-step sign-in is optional. A browser is remembered for 1 day.")
      );
      expect(api.state.rememberedBrowserDays).toBe(1);
    });

    it.each(["0", "31", "2.5", ""])("refuses %j days before anything is sent", async (typed) => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator(true) });
      const changeSettings = vi.spyOn(api.twoStepSignIn, "changeSettings");
      renderWithApi(<TwoStepSignInSection />, api);

      await remember();
      fireEvent.change(days(), { target: { value: typed } });
      save();

      expect(await screen.findByText("Enter a whole number of days from 1 to 30.")).toBeTruthy();
      expect(changeSettings).not.toHaveBeenCalled();
      expect(api.state.rememberedBrowserDays).toBe(7);
    });
  });
});
