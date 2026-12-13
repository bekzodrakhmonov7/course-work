import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { createFakeApi, fakeUser, type FakeApi } from "@/lib/api/fake";
import { ApiError } from "@/lib/api/errors";
import { renderWithApi } from "@/test/render-with-api";
import { passwordRefused } from "@/test/refusals";
import ResetPasswordPage from "./page";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), query: "" }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: navigation.push, replace: navigation.replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(navigation.query),
}));

beforeEach(() => {
  navigation.query = "token=good-token";
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.clearAllMocks();
});

const NOT_VALID = "This reset link is no longer valid.";
const PASSWORD = "a-long-enough-password";

/** A wiki where the user nina@example.com was emailed a reset link that carries `good-token`. */
function ninaForgot(seed: Parameters<typeof createFakeApi>[0] = {}): FakeApi {
  const nina = fakeUser({ email: "nina@example.com", full_name: "Nina Novak" });
  return createFakeApi({ ...seed, users: [nina, ...(seed.users ?? [])] });
}

const passwordField = () => screen.getByLabelText("New password") as HTMLInputElement;
const type = (value: string) => fireEvent.change(passwordField(), { target: { value } });
const submit = () => fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
const requirement = (text: string | RegExp) => screen.getByText(text).closest("li")!.getAttribute("data-state");

describe("ResetPasswordPage", () => {
  it("shows the password requirements and checks the length as the person types", async () => {
    renderWithApi(<ResetPasswordPage />, ninaForgot());

    expect(await screen.findByText("12 to 128 characters long")).toBeTruthy();
    expect(requirement("12 to 128 characters long")).toBe("pending");
    expect(screen.getByText(/does not contain your email address/i)).toBeTruthy();
    expect(screen.getByText(/does not contain your name/i)).toBeTruthy();
    expect(screen.getByText(/not on the list of unsafe passwords/i)).toBeTruthy();

    type("short");
    expect(requirement("12 to 128 characters long")).toBe("unmet");

    type(PASSWORD);
    expect(requirement("12 to 128 characters long")).toBe("met");
    // Whose link this is is not known here, so these two stay unjudged.
    expect(requirement("Does not contain your email address (checked when you submit)")).toBe("pending");
    expect(requirement("Does not contain your name (checked when you submit)")).toBe("pending");
  });

  it("judges the length by the password rule in force and refuses a password longer than it allows", async () => {
    const api = ninaForgot({ passwordRule: { shortest: 8, longest: 64 } });
    const reset = vi.spyOn(api.auth, "resetPassword");
    renderWithApi(<ResetPasswordPage />, api);

    type("k".repeat(65));
    expect(await screen.findByText("8 to 64 characters long")).toBeTruthy();
    expect(requirement("8 to 64 characters long")).toBe("unmet");
    submit();

    expect(await screen.findByText("The password must be at most 64 characters long")).toBeTruthy();
    expect(reset).not.toHaveBeenCalled();
  });

  it("sets the new password, stores no session and sends the person to the sign-in page", async () => {
    const api = ninaForgot();
    renderWithApi(<ResetPasswordPage />, api);

    type(PASSWORD);
    submit();

    // The sign-in page shows the note for this address.
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?reset=1"));
    expect(api.state.password).toBe(PASSWORD);
    expect(api.state.currentUser).toBeNull();
  });

  it("does not send a password that is too short", async () => {
    const api = ninaForgot();
    const reset = vi.spyOn(api.auth, "resetPassword");
    renderWithApi(<ResetPasswordPage />, api);
    await screen.findByText("12 to 128 characters long");

    type("short");
    submit();

    expect(await screen.findByText("The password must be at least 12 characters long")).toBeTruthy();
    expect(reset).not.toHaveBeenCalled();
  });

  it("tells the person after submitting that the password is on the list of unsafe passwords, and the link still works", async () => {
    const api = ninaForgot();
    api.refuse("auth.resetPassword", passwordRefused("unsafe", "The password is on the list of unsafe passwords"));
    renderWithApi(<ResetPasswordPage />, api);

    type("password1234");
    submit();

    expect(await screen.findByText("The password is on the list of unsafe passwords")).toBeTruthy();
    expect(requirement(/^Is on the list of unsafe passwords/)).toBe("unmet");
    expect(navigation.replace).not.toHaveBeenCalled();

    api.allow("auth.resetPassword");
    type(PASSWORD);
    expect(requirement(/not on the list of unsafe passwords/i)).toBe("pending");
    submit();
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?reset=1"));
  });

  it("marks the requirement about the email address once the server, which knows whose link it is, refuses", async () => {
    const api = ninaForgot();
    api.refuse(
      "auth.resetPassword",
      passwordRefused("contains_email", "The password must not contain your email address")
    );
    renderWithApi(<ResetPasswordPage />, api);

    type("nina-is-my-secret");
    submit();

    expect(await screen.findByText("The password must not contain your email address")).toBeTruthy();
    expect(requirement("Does not contain your email address")).toBe("unmet");
  });

  it("shows the one 'no longer valid' message once the server refuses the link, with the way back to asking", async () => {
    const api = ninaForgot();
    api.refuse(
      "auth.resetPassword",
      new ApiError("This reset link is no longer valid. Ask for a new one", 410, undefined, {
        code: "reset_link_not_valid",
      })
    );
    renderWithApi(<ResetPasswordPage />, api);

    type(PASSWORD);
    submit();

    expect(await screen.findByText(NOT_VALID)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ask for a new link" }).getAttribute("href")).toBe("/forgot-password");
    // The form is gone: there is nothing left to try with this link.
    expect(screen.queryByLabelText("New password")).toBeNull();
    expect(navigation.replace).not.toHaveBeenCalled();
    expect(api.state.password).toBeNull();
  });

  it("shows the same message for a link that carries no token", () => {
    navigation.query = "";
    renderWithApi(<ResetPasswordPage />, ninaForgot());

    expect(screen.getByText(NOT_VALID)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ask for a new link" }).getAttribute("href")).toBe("/forgot-password");
    expect(screen.queryByLabelText("New password")).toBeNull();
  });

  it("works while someone else is signed in, and leaves their session alone", async () => {
    const other = fakeUser({ email: "other@example.com", full_name: "Other" });
    const api = ninaForgot({ users: [other], currentUser: other });
    renderWithApi(<ResetPasswordPage />, api);

    // The other user's session is restored, and the page neither leaves nor hides the form.
    await waitFor(() => expect(api.state.currentUser).toBe(other));
    expect(navigation.push).not.toHaveBeenCalled();
    expect(navigation.replace).not.toHaveBeenCalled();

    type(PASSWORD);
    submit();

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?reset=1"));
    expect(api.state.password).toBe(PASSWORD);
    expect(api.state.currentUser).toBe(other);
  });
});
