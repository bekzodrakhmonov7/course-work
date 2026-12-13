import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { createFakeApi, fakeUser, type FakeApi } from "@/lib/api/fake";
import { renderWithApi } from "@/test/render-with-api";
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

/** A wiki where nina@example.com was emailed an unlock link that carries `good-token`. */
async function wikiWithNina(seed: Parameters<typeof createFakeApi>[0] = {}): Promise<FakeApi> {
  const nina = fakeUser({ email: "nina@example.com", full_name: "Nina Novak" });
  return createFakeApi({ ...seed, users: [nina, ...(seed.users ?? [])] });
}

const wayToSignIn = () => screen.getByRole("link", { name: "Back to sign in" }).getAttribute("href");

describe("UnlockPage", () => {
  it("uses the link at once, sends the person to the sign-in page with the note, and signs nobody in", async () => {
    const api = await wikiWithNina();
    const unlock = vi.spyOn(api.auth, "unlock");
    renderWithApi(<UnlockPage />, api);

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?unlocked=1"));

    expect(unlock).toHaveBeenCalledWith("good-token");
    expect(screen.queryByText(NOT_VALID)).toBeNull();
    expect(api.state.currentUser).toBeNull();
  });

  it("uses the link once when React runs the page's effects twice", async () => {
    const api = await wikiWithNina();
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

  it("shows the one 'no longer valid' message once the server refuses the link, with the way to the sign-in page", async () => {
    const api = await wikiWithNina();
    api.refuse("auth.unlock", new ApiError(NOT_VALID, 410, undefined, { code: "unlock_link_not_valid" }));
    renderWithApi(<UnlockPage />, api);

    expect(await screen.findByText(NOT_VALID)).toBeTruthy();
    expect(wayToSignIn()).toBe("/login");
    expect(navigation.replace).not.toHaveBeenCalled();
  });

  it("shows the same message for a link that carries no token, without asking the wiki", async () => {
    navigation.query = "";
    const api = await wikiWithNina();
    const unlock = vi.spyOn(api.auth, "unlock");
    renderWithApi(<UnlockPage />, api);

    expect(screen.getByText(NOT_VALID)).toBeTruthy();
    expect(wayToSignIn()).toBe("/login");
    expect(unlock).not.toHaveBeenCalled();
  });

  it("does not call a link 'no longer valid' when the wiki could not be asked", async () => {
    const api = await wikiWithNina();
    vi.spyOn(api.auth, "unlock").mockRejectedValue(new ApiError("Too many requests. Try again in a minute.", 429));
    renderWithApi(<UnlockPage />, api);

    expect(await screen.findByText("Too many requests. Try again in a minute.")).toBeTruthy();
    expect(screen.queryByText(NOT_VALID)).toBeNull();
    expect(wayToSignIn()).toBe("/login");
    expect(navigation.replace).not.toHaveBeenCalled();
  });

  it("works while someone else is signed in, and leaves their session alone", async () => {
    const other = fakeUser({ email: "other@example.com", full_name: "Other" });
    const api = await wikiWithNina({ users: [other], currentUser: other });
    renderWithApi(<UnlockPage />, api);

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?unlocked=1"));

    await waitFor(() => expect(api.state.currentUser).toBe(other));
    // That session still answers.
    expect(await api.hubs.list()).toEqual([]);
  });
});
