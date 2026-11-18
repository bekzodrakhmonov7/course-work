import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { createFakeApi, fakeUser, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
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
  return createFakeApi({
    ...seed,
    users: [nina, ...(seed.users ?? [])],
    resetTokens: { "good-token": nina.id },
  });
}

const passwordField = () => screen.getByLabelText("New password") as HTMLInputElement;
const type = (value: string) => fireEvent.change(passwordField(), { target: { value } });
const submit = () => fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
const requirement = (text: string | RegExp) => screen.getByText(text).closest("li")!.getAttribute("data-state");

describe("ResetPasswordPage", () => {
  it("shows the password requirements and checks the length as the person types", () => {
    renderWithApi(<ResetPasswordPage />, ninaForgot());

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

  it("sets the new password, stores no session and sends the person to the sign-in page", async () => {
    const api = ninaForgot();
    renderWithApi(<ResetPasswordPage />, api);

    type(PASSWORD);
    submit();

    // The sign-in page shows the note for this address.
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?reset=1"));
    expect(api.state.signInPassword).toBe(PASSWORD);
    expect(localStorage.getItem("course_work_token")).toBeNull();
    expect(api.state.currentUser).toBeNull();
  });

  it("does not send a password that is too short", async () => {
    const api = ninaForgot();
    const reset = vi.spyOn(api.auth, "resetPassword");
    renderWithApi(<ResetPasswordPage />, api);

    type("short");
    submit();

    expect(await screen.findByText("The password must be at least 12 characters long")).toBeTruthy();
    expect(reset).not.toHaveBeenCalled();
  });

  it("tells the person after submitting that the password is on the list of unsafe passwords, and the link still works", async () => {
    const api = ninaForgot({ unsafePasswords: ["password1234"] });
    renderWithApi(<ResetPasswordPage />, api);

    type("password1234");
    submit();

    expect(await screen.findByText("The password is on the list of unsafe passwords")).toBeTruthy();
    expect(requirement(/^Is on the list of unsafe passwords/)).toBe("unmet");
    expect(navigation.replace).not.toHaveBeenCalled();

    type(PASSWORD);
    expect(requirement(/not on the list of unsafe passwords/i)).toBe("pending");
    submit();
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?reset=1"));
  });

  it("marks the requirement about the email address once the server, which knows whose link it is, refuses", async () => {
    renderWithApi(<ResetPasswordPage />, ninaForgot());

    type("nina-is-my-secret");
    submit();

    expect(await screen.findByText("The password must not contain your email address")).toBeTruthy();
    expect(requirement("Does not contain your email address")).toBe("unmet");
  });

  it.each([
    ["unknown, used, expired or replaced", (api: FakeApi) => void (api.state.resetTokens = {})],
    ["of a user deactivated since", (api: FakeApi) => void (api.state.users[0].is_active = false)],
  ])("shows the one 'no longer valid' message for a link that is %s, with the way back to asking", async (_why, spoil) => {
    const api = ninaForgot();
    spoil(api);
    renderWithApi(<ResetPasswordPage />, api);

    type(PASSWORD);
    submit();

    expect(await screen.findByText(NOT_VALID)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ask for a new link" }).getAttribute("href")).toBe("/forgot-password");
    // The form is gone: there is nothing left to try with this link.
    expect(screen.queryByLabelText("New password")).toBeNull();
    expect(navigation.replace).not.toHaveBeenCalled();
    expect(api.state.signInPassword).toBe("password");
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
    signedInFakeApi({ currentUser: other });
    const api = ninaForgot({ users: [other], currentUser: other });
    renderWithApi(<ResetPasswordPage />, api);

    // The other user's session is restored, and the page neither leaves nor hides the form.
    await waitFor(() => expect(api.state.currentUser).toBe(other));
    expect(navigation.push).not.toHaveBeenCalled();
    expect(navigation.replace).not.toHaveBeenCalled();

    type(PASSWORD);
    submit();

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?reset=1"));
    expect(api.state.signInPassword).toBe(PASSWORD);
    expect(localStorage.getItem("course_work_token")).toBe(`fake-token-${other.id}`);
    expect(api.state.currentUser).toBe(other);
  });
});
