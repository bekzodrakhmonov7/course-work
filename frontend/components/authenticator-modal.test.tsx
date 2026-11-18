import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { useAuth } from "@/components/auth-provider";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { AuthenticatorModal } from "./authenticator-modal";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const NOT_SET_UP = "No authenticator is set up. Signing in asks for your password only.";
const SET_UP = "An authenticator is set up. Signing in asks for a code from it after your password.";

/** The dialog once the session is restored. */
function Harness() {
  const { user } = useAuth();
  return user ? <AuthenticatorModal onClose={vi.fn()} /> : null;
}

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

    await beginWith("not-the-password");

    expect(await screen.findByText("The current password is not correct")).toBeTruthy();
    expect(screen.queryByText(api.state.authenticatorSecret)).toBeNull();
  });

  it("sets nothing up on a wrong first code, and says so", async () => {
    const { api, user } = await openDialog();
    await beginWith(api.state.signInPassword);

    await confirmWith("000000");

    expect(await screen.findByText("That code is not correct.")).toBeTruthy();
    expect(user.has_authenticator).toBe(false);
    // The same secret is still there to try again with.
    expect(screen.getByText(api.state.authenticatorSecret)).toBeTruthy();
  });

  it("sets the authenticator up on a right first code, and says so, here and when opened again", async () => {
    const { api, user } = await openDialog();
    await beginWith(api.state.signInPassword);

    await confirmWith(api.state.authenticatorCode);

    expect(await screen.findByText(SET_UP)).toBeTruthy();
    expect(user.has_authenticator).toBe(true);
    expect(screen.queryByText(api.state.authenticatorSecret)).toBeNull();

    cleanup();
    renderWithApi(<Harness />, api);
    expect(await screen.findByText(SET_UP)).toBeTruthy();
  });
});
