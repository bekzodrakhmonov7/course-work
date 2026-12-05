import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { createFakeApi, fakeInvitation, fakeUser, type FakeApi } from "@/lib/api/fake";
import { ApiError } from "@/lib/api/errors";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import AcceptInvitationPage from "./page";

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

const NOT_VALID = "This invitation is no longer valid. Ask a system administrator for a new one.";
const PASSWORD = "a-long-enough-password";

/** The server's refusal of a password by the requirement of the password rule that failed. */
const passwordRefused = (requirement: string, sentence: string) =>
  new ApiError(sentence, 422, undefined, { code: "password_refused", requirement });

/** A wiki with one pending invitation, for nina@example.com, whose link carries `good-token`. */
function invitedNina(seed: Parameters<typeof createFakeApi>[0] = {}): FakeApi {
  const invitation = fakeInvitation({ email: "nina@example.com", role: "admin" });
  return createFakeApi({
    ...seed,
    invitations: [invitation],
    invitationTokens: { "good-token": invitation.id },
  });
}

const nameField = () => screen.getByLabelText("Full name") as HTMLInputElement;
const passwordField = () => screen.getByLabelText("Password") as HTMLInputElement;
const type = (field: HTMLInputElement, value: string) => fireEvent.change(field, { target: { value } });
const submit = () => fireEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
const requirement = (text: string | RegExp) => screen.getByText(text).closest("li")!.getAttribute("data-state");

describe("AcceptInvitationPage", () => {
  it("shows the password requirements and checks them as the person types", () => {
    renderWithApi(<AcceptInvitationPage />, invitedNina());

    expect(requirement("12 to 128 characters long")).toBe("pending");
    expect(requirement("Does not contain your name")).toBe("pending");
    expect(screen.getByText(/does not contain your email address/i)).toBeTruthy();
    expect(screen.getByText(/not on the list of unsafe passwords/i)).toBeTruthy();

    type(nameField(), "Nina Novak");
    type(passwordField(), "short");
    expect(requirement("12 to 128 characters long")).toBe("unmet");
    expect(requirement("Does not contain your name")).toBe("met");

    type(passwordField(), "my-NINA novak-password");
    expect(requirement("12 to 128 characters long")).toBe("met");
    expect(requirement("Does not contain your name")).toBe("unmet");

    type(passwordField(), PASSWORD);
    expect(requirement("12 to 128 characters long")).toBe("met");
    expect(requirement("Does not contain your name")).toBe("met");
    // The invited address is not known here, so this one stays unjudged.
    expect(requirement("Does not contain your email address (checked when you submit)")).toBe("pending");
  });

  it("makes the person a user, signs them in and opens the wiki", async () => {
    const api = invitedNina();
    renderWithApi(<AcceptInvitationPage />, api);

    type(nameField(), "Nina Novak");
    type(passwordField(), PASSWORD);
    submit();

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/dashboard"));
    const nina = api.state.users.find((u) => u.email === "nina@example.com")!;
    expect(nina).toMatchObject({ full_name: "Nina Novak", role: "admin", is_active: true });
    // The browser's session is Nina's, an ordinary one.
    expect(api.state.currentUser).toBe(nina);
    expect(api.state.setUpSession).toBe(false);
    expect(api.state.invitations[0].status).toBe("accepted");
  });

  it("while two-step sign-in is required, opens the wiki with a set-up session, which shows set-up there", async () => {
    const api = invitedNina({ requirement: "required" });
    renderWithApi(<AcceptInvitationPage />, api);

    type(nameField(), "Nina Novak");
    type(passwordField(), PASSWORD);
    submit();

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/dashboard"));
    const nina = api.state.users.find((u) => u.email === "nina@example.com")!;
    expect(api.state.currentUser).toBe(nina);
    expect(api.state.setUpSession).toBe(true);
  });

  it("does not send a password that fails a requirement it can check itself", async () => {
    const api = invitedNina();
    const accept = vi.spyOn(api.invitations, "accept");
    renderWithApi(<AcceptInvitationPage />, api);

    type(nameField(), "Nina Novak");
    type(passwordField(), "short");
    submit();

    expect(await screen.findByText("The password must be at least 12 characters long")).toBeTruthy();
    expect(accept).not.toHaveBeenCalled();
  });

  it("tells the person after submitting that the password is on the list of unsafe passwords, and lets them try again", async () => {
    const api = invitedNina();
    api.refuse("invitations.accept", passwordRefused("unsafe", "The password is on the list of unsafe passwords"));
    renderWithApi(<AcceptInvitationPage />, api);

    type(nameField(), "Nina Novak");
    type(passwordField(), "password1234");
    expect(requirement(/not on the list of unsafe passwords/i)).toBe("pending");
    submit();

    expect(await screen.findByText("The password is on the list of unsafe passwords")).toBeTruthy();
    expect(requirement(/^Is on the list of unsafe passwords/)).toBe("unmet");
    expect(navigation.replace).not.toHaveBeenCalled();
    expect(api.state.invitations[0].status).toBe("pending");

    api.allow("invitations.accept");
    type(passwordField(), PASSWORD);
    expect(requirement(/not on the list of unsafe passwords/i)).toBe("pending");
    submit();
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/dashboard"));
  });

  it("marks the requirement about the email address once the server, which knows the invited address, refuses", async () => {
    const api = invitedNina();
    api.refuse(
      "invitations.accept",
      passwordRefused("contains_email", "The password must not contain your email address")
    );
    renderWithApi(<AcceptInvitationPage />, api);

    type(nameField(), "N. Novak");
    type(passwordField(), "nina-is-my-secret");
    submit();

    expect(await screen.findByText("The password must not contain your email address")).toBeTruthy();
    expect(requirement("Does not contain your email address")).toBe("unmet");
  });

  it("shows the one 'no longer valid' message once the server refuses the link as no longer valid", async () => {
    const api = invitedNina();
    api.refuse(
      "invitations.accept",
      new ApiError("This invitation is no longer valid. Ask a system administrator for a new one", 410, undefined, {
        code: "invitation_not_valid",
      })
    );
    renderWithApi(<AcceptInvitationPage />, api);

    type(nameField(), "Nina Novak");
    type(passwordField(), PASSWORD);
    submit();

    expect(await screen.findByText(NOT_VALID)).toBeTruthy();
    // The form is gone: there is nothing left to try with this link.
    expect(screen.queryByLabelText("Password")).toBeNull();
    expect(navigation.replace).not.toHaveBeenCalled();
    expect(api.state.users).toHaveLength(0);
  });

  it("shows the same message for a link that carries no token", () => {
    navigation.query = "";
    renderWithApi(<AcceptInvitationPage />, invitedNina());

    expect(screen.getByText(NOT_VALID)).toBeTruthy();
    expect(screen.queryByLabelText("Password")).toBeNull();
  });

  it("works while someone else is signed in, and the new session replaces theirs", async () => {
    const other = fakeUser({ email: "other@example.com", full_name: "Other" });
    const { api: signedIn } = signedInFakeApi({ currentUser: other });
    const api = invitedNina({ users: signedIn.state.users, currentUser: other });
    renderWithApi(<AcceptInvitationPage />, api);

    // The other user's session is restored, and the page neither leaves nor hides the form.
    await waitFor(() => expect(api.state.currentUser).toBe(other));
    expect(navigation.push).not.toHaveBeenCalled();
    expect(navigation.replace).not.toHaveBeenCalled();

    type(nameField(), "Nina Novak");
    type(passwordField(), PASSWORD);
    submit();

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/dashboard"));
    const nina = api.state.users.find((u) => u.email === "nina@example.com")!;
    // The session of the other user was replaced by Nina's.
    expect(api.state.currentUser).toBe(nina);
  });
});
