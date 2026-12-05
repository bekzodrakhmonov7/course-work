import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { useAuth } from "@/components/auth-provider";
import { fakeUser } from "@/lib/api/fake";
import { ApiError } from "@/lib/api/errors";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { AuthenticatorModal } from "./authenticator-modal";

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.clearAllMocks();
});

const NOT_SET_UP = "No authenticator is set up. Signing in asks for your password only.";
const SET_UP = "An authenticator is set up. Signing in asks for a code from it after your password.";

const onClose = vi.fn();

/** A code from the authenticator. */
const CODE = "123456";
/** The server's answers to a wrong current password and to a wrong code, inside a session. */
const wrongPassword = () =>
  new ApiError("The current password is not correct", 400, undefined, { code: "wrong_current_password" });
const wrongCode = () => new ApiError("That code is not correct.", 400, undefined, { code: "wrong_code" });

/** The dialog once the session is restored. */
function Harness() {
  const { user } = useAuth();
  return user ? <AuthenticatorModal onClose={onClose} /> : null;
}

/** The recovery codes the dialog shows, once it shows them. */
async function shownCodes(): Promise<string[]> {
  const list = await screen.findByRole("list", { name: "Recovery codes", hidden: true });
  return Array.from(list.querySelectorAll("li"), (item) => item.textContent ?? "");
}

const done = () => screen.getByRole("button", { name: "Done", hidden: true }) as HTMLButtonElement;

async function openDialog(has_authenticator = false) {
  const { api, user } = signedInFakeApi({ currentUser: fakeUser({ email: "nina@example.com", has_authenticator }) });
  renderWithApi(<Harness />, api);
  await screen.findByText(has_authenticator ? SET_UP : NOT_SET_UP);
  return { api, user };
}

async function beginWith(password: string) {
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Set up an authenticator" }));
}

async function confirmWith(code: string) {
  fireEvent.change(await screen.findByLabelText("Code"), { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
}

describe("AuthenticatorModal", () => {
  it("says that an authenticator is set up, and then offers no set-up", async () => {
    await openDialog(true);

    expect(screen.getByText(SET_UP)).toBeTruthy();
    expect(screen.queryByLabelText("Current password")).toBeNull();
    expect(screen.queryByRole("button", { name: "Set up an authenticator" })).toBeNull();
  });

  it("says that none is set up, asks for the password, then shows the QR code and the secret as text", async () => {
    const { api } = await openDialog();
    expect(screen.getByText(NOT_SET_UP)).toBeTruthy();

    await beginWith(api.state.signInPassword);

    const qrCode = await screen.findByRole("img", { name: "QR code for your authenticator app" });
    expect(qrCode.tagName.toLowerCase()).toBe("svg");
    expect(screen.getByText(api.state.authenticatorSecret)).toBeTruthy();
    expect(screen.getByLabelText("Code")).toBeTruthy();
  });

  it("refuses a wrong password and shows no secret", async () => {
    const { api } = await openDialog();
    api.refuse("auth.beginAuthenticatorSetUp", wrongPassword());

    await beginWith("not-the-password");

    expect(await screen.findByText("The current password is not correct")).toBeTruthy();
    expect(screen.queryByText(api.state.authenticatorSecret)).toBeNull();
  });

  it("sets nothing up on a wrong first code, and says so", async () => {
    const { api, user } = await openDialog();
    await beginWith(api.state.signInPassword);
    api.refuse("auth.completeAuthenticatorSetUp", wrongCode());

    await confirmWith("000000");

    expect(await screen.findByText("That code is not correct.")).toBeTruthy();
    expect(user.has_authenticator).toBe(false);
    // The same secret is still there to try again with.
    expect(screen.getByText(api.state.authenticatorSecret)).toBeTruthy();
  });

  it("sets the authenticator up on a right first code, then shows the recovery codes once and goes on only after the box is ticked", async () => {
    const { api, user } = await openDialog();
    await beginWith(api.state.signInPassword);

    await confirmWith(CODE);

    const codes = await shownCodes();
    expect(codes).toEqual(api.state.recoveryCodes[user.id]);
    expect(codes).toHaveLength(10);
    expect(user.has_authenticator).toBe(true);
    expect(screen.queryByText(api.state.authenticatorSecret)).toBeNull();
    // Nothing leads on until the box is ticked: not the button, and not closing the dialog.
    const box = screen.getByLabelText("I have saved these codes") as HTMLInputElement;
    expect(box.checked).toBe(false);
    expect(done().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Close", hidden: true }));
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole("list", { name: "Recovery codes", hidden: true })).toBeTruthy();

    fireEvent.click(box);
    fireEvent.click(done());

    expect(await screen.findByText(SET_UP)).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Recovery codes", hidden: true })).toBeNull();

    cleanup();
    renderWithApi(<Harness />, api);
    expect(await screen.findByText(SET_UP)).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Recovery codes", hidden: true })).toBeNull();
  });

  it("offers the recovery codes to copy and to download", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const { api } = await openDialog();
    await beginWith(api.state.signInPassword);
    await confirmWith(CODE);
    const codes = await shownCodes();

    fireEvent.click(screen.getByRole("button", { name: "Copy", hidden: true }));

    expect(writeText).toHaveBeenCalledWith(codes.join("\n"));
    const download = screen.getByRole("link", { name: "Download", hidden: true });
    expect(download.getAttribute("download")).toBe("recovery-codes.txt");
    expect(decodeURIComponent(download.getAttribute("href") ?? "")).toBe(
      `data:text/plain;charset=utf-8,${codes.join("\n")}\n`
    );
  });

  describe("a new set of recovery codes", () => {
    async function askWith(password: string, code: string) {
      fireEvent.click(screen.getByRole("button", { name: "New recovery codes", hidden: true }));
      fireEvent.change(screen.getByLabelText("Current password"), { target: { value: password } });
      fireEvent.change(screen.getByLabelText("Code"), { target: { value: code } });
      fireEvent.click(screen.getByRole("button", { name: "Get new recovery codes", hidden: true }));
    }

    it("is not offered to a user without an authenticator", async () => {
      await openDialog();

      expect(screen.queryByRole("button", { name: "New recovery codes", hidden: true })).toBeNull();
    });

    it("is given for the password and a code, shown once, and gone after the box is ticked", async () => {
      const { api, user } = await openDialog(true);

      await askWith(api.state.signInPassword, CODE);

      const codes = await shownCodes();
      expect(codes).toHaveLength(10);
      expect(codes).toEqual(api.state.recoveryCodes[user.id]);
      expect(done().disabled).toBe(true);

      fireEvent.click(screen.getByLabelText("I have saved these codes"));
      fireEvent.click(done());

      expect(screen.getByText(SET_UP)).toBeTruthy();
      expect(screen.queryByRole("list", { name: "Recovery codes", hidden: true })).toBeNull();
      expect(screen.getByRole("button", { name: "New recovery codes", hidden: true })).toBeTruthy();
    });

    it("is refused on a wrong code, which is said, and the old set stays", async () => {
      const { api, user } = await openDialog(true);
      api.state.recoveryCodes[user.id] = ["AAAA-BBBB-CCCC-DDDD"];
      api.refuse("auth.newRecoveryCodes", wrongCode());

      await askWith(api.state.signInPassword, "000000");

      expect(await screen.findByText("That code is not correct.")).toBeTruthy();
      expect(screen.queryByRole("list", { name: "Recovery codes", hidden: true })).toBeNull();
      expect(api.state.recoveryCodes[user.id]).toEqual(["AAAA-BBBB-CCCC-DDDD"]);
    });
  });

  /** Opens the form of an action on the authenticator and sends the password and a code from it. */
  async function prove(action: string, submit: string, password: string, code: string) {
    fireEvent.click(screen.getByRole("button", { name: action, hidden: true }));
    fireEvent.change(screen.getByLabelText("Current password"), { target: { value: password } });
    fireEvent.change(screen.getByLabelText("Code"), { target: { value: code } });
    fireEvent.click(screen.getByRole("button", { name: submit, hidden: true }));
  }

  it("forgets all remembered browsers at one press, for a user with an authenticator only", async () => {
    await openDialog();
    expect(screen.queryByRole("button", { name: "Forget all browsers", hidden: true })).toBeNull();

    cleanup();
    const { api, user } = await openDialog(true);
    api.state.rememberedBrowsers[user.id] = ["a-browser", "another-browser"];

    fireEvent.click(screen.getByRole("button", { name: "Forget all browsers", hidden: true }));

    expect(await screen.findByText("Every browser asks for a code at your next sign-in.")).toBeTruthy();
    expect(api.state.rememberedBrowsers[user.id]).toBeUndefined();
  });

  it("offers moving and turning off only to a user with an authenticator", async () => {
    await openDialog();
    expect(screen.queryByRole("button", { name: "Move to another device", hidden: true })).toBeNull();
    expect(screen.queryByRole("button", { name: "Turn off", hidden: true })).toBeNull();

    cleanup();
    await openDialog(true);
    expect(screen.getByRole("button", { name: "Move to another device", hidden: true })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Turn off", hidden: true })).toBeTruthy();
  });

  it("does not offer turning off while two-step sign-in is required, and still offers moving", async () => {
    const { api } = signedInFakeApi({
      currentUser: fakeUser({ email: "nina@example.com", has_authenticator: true }),
      requirement: "required",
    });
    renderWithApi(<Harness />, api);
    await screen.findByText(SET_UP);

    expect(screen.queryByRole("button", { name: "Turn off", hidden: true })).toBeNull();
    expect(screen.getByRole("button", { name: "Move to another device", hidden: true })).toBeTruthy();
    expect(screen.getByRole("button", { name: "New recovery codes", hidden: true })).toBeTruthy();
  });

  describe("moving to another device", () => {
    it("asks for the password and a code, shows the new QR code and secret, and after a first code the new recovery codes", async () => {
      const { api, user } = await openDialog(true);
      api.state.recoveryCodes[user.id] = ["AAAA-BBBB-CCCC-DDDD"];

      await prove("Move to another device", "Continue", api.state.signInPassword, CODE);

      expect(await screen.findByRole("img", { name: "QR code for your authenticator app" })).toBeTruthy();
      expect(screen.getByText(api.state.authenticatorSecret)).toBeTruthy();
      // Nothing is moved before the new device's first code.
      expect(api.state.recoveryCodes[user.id]).toEqual(["AAAA-BBBB-CCCC-DDDD"]);

      await confirmWith(CODE);

      const codes = await shownCodes();
      expect(codes).toHaveLength(10);
      expect(codes).toEqual(api.state.recoveryCodes[user.id]);
      fireEvent.click(screen.getByLabelText("I have saved these codes"));
      fireEvent.click(done());
      expect(screen.getByText(SET_UP)).toBeTruthy();
      expect(screen.getByRole("button", { name: "Move to another device", hidden: true })).toBeTruthy();
    });

    it("is refused on a wrong code, which is said, and shows no secret", async () => {
      const { api } = await openDialog(true);
      api.refuse("auth.beginAuthenticatorMove", wrongCode());

      await prove("Move to another device", "Continue", api.state.signInPassword, "000000");

      expect(await screen.findByText("That code is not correct.")).toBeTruthy();
      expect(screen.queryByText(api.state.authenticatorSecret)).toBeNull();
    });
  });

  describe("turning off", () => {
    it("asks for the password and a code, then says that none is set up and offers set-up", async () => {
      const { api, user } = await openDialog(true);

      await prove("Turn off", "Turn off the authenticator", api.state.signInPassword, CODE);

      expect(await screen.findByText(NOT_SET_UP)).toBeTruthy();
      expect(user.has_authenticator).toBe(false);
      expect(screen.getByRole("button", { name: "Set up an authenticator", hidden: true })).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Turn off", hidden: true })).toBeNull();
    });

    it("is refused on a wrong password, which is said, and the authenticator stays", async () => {
      const { api, user } = await openDialog(true);
      api.refuse("auth.turnOffAuthenticator", wrongPassword());

      await prove("Turn off", "Turn off the authenticator", "not-the-password", CODE);

      expect(await screen.findByText("The current password is not correct")).toBeTruthy();
      expect(user.has_authenticator).toBe(true);
      expect(screen.queryByText(NOT_SET_UP)).toBeNull();
    });
  });
});
