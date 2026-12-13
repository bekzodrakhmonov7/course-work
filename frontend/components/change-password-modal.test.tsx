import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { useAuth } from "@/components/auth-provider";
import { fakeUser } from "@/lib/api/fake";
import { ApiError, LOCKOUT } from "@/lib/api/errors";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { passwordRefused } from "@/test/refusals";
import { ChangePasswordModal } from "./change-password-modal";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const NEW_PASSWORD = "copper-window-harvest";
const maria = () => fakeUser({ email: "maria.petrova@example.com", full_name: "Maria Petrova" });

/** The dialog once the session is restored, beside a line that says who is signed in. */
function Harness({ onClose }: { onClose: () => void }) {
  const { user } = useAuth();
  if (!user) return null;
  return (
    <>
      <p>Signed in as {user.email}</p>
      <ChangePasswordModal onClose={onClose} />
    </>
  );
}

async function openDialog(seed: Parameters<typeof signedInFakeApi>[0] = {}) {
  const { api } = signedInFakeApi({ currentUser: maria(), ...seed });
  const onClose = vi.fn();
  renderWithApi(<Harness onClose={onClose} />, api);
  await screen.findByLabelText("Current password");
  return { api, onClose };
}

function fill(current: string, next: string, confirm = next) {
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: current } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: next } });
  fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: confirm } });
}

// The button's name starts with its icon's ligature.
const submit = () => fireEvent.click(screen.getByRole("button", { name: /Change password$/ }));
const stateOf = (text: string) => screen.getByText(text).closest("li")!.getAttribute("data-state");

describe("ChangePasswordModal", () => {
  it("changes the password, closes, and leaves the user signed in", async () => {
    const { api, onClose } = await openDialog();

    fill("password", NEW_PASSWORD);
    submit();

    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.state.password).toBe(NEW_PASSWORD);
    expect(screen.getByText("Signed in as maria.petrova@example.com")).toBeTruthy();
  });

  it("shows the requirements as the user types the new password", async () => {
    await openDialog();

    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "petrova" } });
    expect(stateOf("12 to 128 characters long")).toBe("unmet");

    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "river-Maria.Petrova-stone" } });
    expect(stateOf("12 to 128 characters long")).toBe("met");
    expect(stateOf("Does not contain your email address")).toBe("unmet");
  });

  it("judges the length by the password rule in force", async () => {
    const { api, onClose } = await openDialog({ passwordRule: { shortest: 8, longest: 64 } });

    fill("password", "river-gate");
    expect(await screen.findByText("8 to 64 characters long")).toBeTruthy();
    expect(stateOf("8 to 64 characters long")).toBe("met");
    submit();

    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.state.password).toBe("river-gate");
  });

  it("shows the usual error on a wrong current password, and the lockout message without a button once the address is locked out", async () => {
    const lockedOut =
      "Too many sign-in attempts. Please try again in 15 minutes, or get an email with a link to sign in sooner.";
    const { api, onClose } = await openDialog();
    api.refuse(
      "auth.changePassword",
      new ApiError("The current password is not correct", 400, undefined, { code: "wrong_current_password" })
    );

    fill("not-the-current-one", NEW_PASSWORD);
    submit();
    expect(await screen.findByText("The current password is not correct")).toBeTruthy();
    expect(screen.queryByText(lockedOut)).toBeNull();

    api.refuse("auth.changePassword", new ApiError(lockedOut, 429, undefined, { code: LOCKOUT }));
    fill("password", NEW_PASSWORD);
    submit();

    expect(await screen.findByText(lockedOut)).toBeTruthy();
    expect(screen.queryByText("The current password is not correct")).toBeNull();
    expect(screen.queryByRole("button", { name: /Email me a link/ })).toBeNull();
    expect(api.state.password).toBeNull();
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByText("Signed in as maria.petrova@example.com")).toBeTruthy();
  });

  it("tells after submitting that the new password is on the list of unsafe passwords, until it is edited", async () => {
    const { api, onClose } = await openDialog();
    api.refuse(
      "auth.changePassword",
      passwordRefused("unsafe", "The password is on the list of unsafe passwords")
    );

    fill("password", "QwertyUiop123");
    submit();

    expect(await screen.findByText("The password is on the list of unsafe passwords")).toBeTruthy();
    expect(stateOf("Is on the list of unsafe passwords, choose another one")).toBe("unmet");
    expect(api.state.password).toBeNull();
    expect(onClose).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "QwertyUiop1234" } });
    expect(stateOf("Is not on the list of unsafe passwords (checked when you submit)")).toBe("pending");
  });

  it("does not ask the API about a new password it can see breaks a requirement", async () => {
    const { api } = await openDialog();
    const changePassword = vi.spyOn(api.auth, "changePassword");

    fill("password", "too-short");
    submit();

    expect(await screen.findByText("The password must be at least 12 characters long")).toBeTruthy();
    expect(changePassword).not.toHaveBeenCalled();
  });

  it("does not submit when the new password and its confirmation differ", async () => {
    const { api } = await openDialog();
    const changePassword = vi.spyOn(api.auth, "changePassword");

    fill("password", NEW_PASSWORD, "copper-window-harvesr");
    submit();

    // Once under the confirmation field, once in the banner.
    await waitFor(() => expect(screen.getAllByText("Passwords do not match")).toHaveLength(2));
    expect(changePassword).not.toHaveBeenCalled();
  });
});
