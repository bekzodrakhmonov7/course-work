import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { createFakeApi, fakeUser, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import UnlockPage from "./page";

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

const NOT_VALID = "This link is no longer valid.";

/** A wiki where nina@example.com is locked out and was emailed an unlock link that carries `good-token`. */
async function ninaIsLockedOut(seed: Parameters<typeof createFakeApi>[0] = {}): Promise<FakeApi> {
  const nina = fakeUser({ email: "nina@example.com", full_name: "Nina Novak" });
  const api = createFakeApi({
    ...seed,
    users: [nina, ...(seed.users ?? [])],
    unlockTokens: { "good-token": nina.id },
  });
  for (let attempt = 1; attempt <= 5; attempt++) await api.auth.signIn({ email: "nina@example.com", password: "wrong" }).catch(() => {});
  await expect(api.auth.signIn({ email: "nina@example.com", password: "password" })).rejects.toMatchObject({ code: "lockout" });
  return api;
}

const wayToSignIn = () => screen.getByRole("link", { name: "Back to sign in" }).getAttribute("href");

describe("UnlockPage", () => {
  it("uses the link at once, sends the person to the sign-in page with the note, and signs nobody in", async () => {
    const api = await ninaIsLockedOut();
    renderWithApi(<UnlockPage />, api);

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?unlocked=1"));

    expect(screen.queryByText(NOT_VALID)).toBeNull();
    expect(localStorage.getItem("course_work_token")).toBeNull();
    expect(api.state.currentUser).toBeNull();
    // Sign-in is open again, with the password as it was.
    expect((await api.auth.signIn({ email: "nina@example.com", password: "password" })).user.email).toBe("nina@example.com");
  });

  it("uses the link once when React runs the page's effects twice", async () => {
    const api = await ninaIsLockedOut();
    const unlock = vi.spyOn(api.auth, "unlock");
    renderWithApi(
      <StrictMode>
        <UnlockPage />
      </StrictMode>,
      api
    );

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?unlocked=1"));

    expect(unlock).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(NOT_VALID)).toBeNull();
  });

  it.each([
    ["unknown, used, expired or replaced", (api: FakeApi) => void (api.state.unlockTokens = {})],
    ["of a user deactivated since", (api: FakeApi) => void (api.state.users[0].is_active = false)],
  ])("shows the one 'no longer valid' message for a link that is %s, with the way to the sign-in page", async (_why, spoil) => {
    const api = await ninaIsLockedOut();
    spoil(api);
    renderWithApi(<UnlockPage />, api);

    expect(await screen.findByText(NOT_VALID)).toBeTruthy();
    expect(wayToSignIn()).toBe("/login");
    expect(navigation.replace).not.toHaveBeenCalled();
  });

  it("shows the same message for a link that carries no token, without asking the wiki", async () => {
    navigation.query = "";
    const api = await ninaIsLockedOut();
    const unlock = vi.spyOn(api.auth, "unlock");
    renderWithApi(<UnlockPage />, api);

    expect(screen.getByText(NOT_VALID)).toBeTruthy();
    expect(wayToSignIn()).toBe("/login");
    expect(unlock).not.toHaveBeenCalled();
  });

  it("does not call a link 'no longer valid' when the wiki could not be asked", async () => {
    const api = await ninaIsLockedOut();
    vi.spyOn(api.auth, "unlock").mockRejectedValue(new ApiError("Too many requests. Try again in a minute.", 429));
    renderWithApi(<UnlockPage />, api);

    expect(await screen.findByText("Too many requests. Try again in a minute.")).toBeTruthy();
    expect(screen.queryByText(NOT_VALID)).toBeNull();
    expect(wayToSignIn()).toBe("/login");
    expect(navigation.replace).not.toHaveBeenCalled();
  });

  it("works while someone else is signed in, and leaves their session alone", async () => {
    const other = fakeUser({ email: "other@example.com", full_name: "Other" });
    signedInFakeApi({ currentUser: other });
    const api = await ninaIsLockedOut({ users: [other] });
    renderWithApi(<UnlockPage />, api);

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?unlocked=1"));

    await waitFor(() => expect(api.state.currentUser).toBe(other));
    expect(localStorage.getItem("course_work_token")).toBe(`fake-token-${other.id}`);
    // That session still answers.
    expect(await api.hubs.list()).toEqual([]);
  });
});
