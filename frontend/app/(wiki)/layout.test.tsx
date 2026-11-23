import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { createFakeApi, fakeHub, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import WikiShellLayout from "./layout";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => ({}),
  usePathname: () => "/dashboard",
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.clearAllMocks();
});

const BEGIN = "Set up an authenticator";

/** The shell as Nina sees it with a set-up session: two-step sign-in is required and she has no authenticator. */
function renderWithSetUpSession() {
  const nina = fakeUser({ email: "nina@example.com" });
  // The browser's session cookie: a set-up session of Nina's.
  const api = createFakeApi({ users: [nina], requirement: "required", currentUser: nina, setUpSession: true });
  renderWithApi(<WikiShellLayout>the page</WikiShellLayout>, api);
  return { api, nina };
}

describe("the shell", () => {
  it("shows the wiki to an ordinary session", async () => {
    const { api } = signedInFakeApi();
    renderWithApi(<WikiShellLayout>the page</WikiShellLayout>, api);

    expect(await screen.findByText("the page")).toBeTruthy();
    expect(screen.queryByRole("button", { name: BEGIN })).toBeNull();
  });

  it("shows set-up and nothing else to a set-up session", async () => {
    renderWithSetUpSession();

    expect(await screen.findByRole("button", { name: BEGIN })).toBeTruthy();
    expect(screen.queryByText("the page")).toBeNull();
    expect(screen.queryByText("Dashboard")).toBeNull();
    // The session was opened with the password a moment ago: it is not asked again.
    expect(screen.queryByLabelText("Current password")).toBeNull();
  });

  it("sets up without the password, shows the recovery codes, and opens the wiki only once they are saved", async () => {
    const { api, nina } = renderWithSetUpSession();

    fireEvent.click(await screen.findByRole("button", { name: BEGIN }));
    expect(await screen.findByRole("img", { name: "QR code for your authenticator app" })).toBeTruthy();
    expect(screen.getByText(api.state.authenticatorSecret)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Code"), { target: { value: api.state.authenticatorCode } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    const codes = await screen.findByRole("list", { name: "Recovery codes" });
    expect(codes.querySelectorAll("li")).toHaveLength(10);
    expect(nina.has_authenticator).toBe(true);
    expect(screen.queryByText("the page")).toBeNull();
    const done = screen.getByRole("button", { name: "Done" }) as HTMLButtonElement;
    expect(done.disabled).toBe(true);

    fireEvent.click(screen.getByLabelText("I have saved these codes"));
    fireEvent.click(done);

    expect(await screen.findByText("the page")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Recovery codes" })).toBeNull();
    // The ordinary session replaced the set-up session.
    expect(api.state.currentUser).toBe(nina);
    expect(api.state.setUpSession).toBe(false);
    expect(await api.hubs.list()).toEqual([]);
  });

  it("opens the wiki after a reload while the recovery codes are shown: set-up is done, and the session is ordinary", async () => {
    const { api, nina } = renderWithSetUpSession();

    fireEvent.click(await screen.findByRole("button", { name: BEGIN }));
    fireEvent.change(await screen.findByLabelText("Code"), { target: { value: api.state.authenticatorCode } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await screen.findByRole("list", { name: "Recovery codes" });
    expect(screen.queryByText("the page")).toBeNull();
    expect(api.state.currentUser).toBe(nina);
    expect(api.state.setUpSession).toBe(false);

    // A reload: the page is built anew, with the session cookie the browser has.
    cleanup();
    renderWithApi(<WikiShellLayout>the page</WikiShellLayout>, api);

    expect(await screen.findByText("the page")).toBeTruthy();
    expect(screen.queryByRole("button", { name: BEGIN })).toBeNull();
  });

  it("says that a first code is wrong and stays in set-up", async () => {
    const { nina } = renderWithSetUpSession();

    fireEvent.click(await screen.findByRole("button", { name: BEGIN }));
    fireEvent.change(await screen.findByLabelText("Code"), { target: { value: "000000" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    expect(await screen.findByText("That code is not correct.")).toBeTruthy();
    expect(nina.has_authenticator).toBe(false);
    expect(screen.queryByText("the page")).toBeNull();
  });

  describe("the notice of delayed indexing", () => {
    const NOTICE = "Indexing has been delayed for longer than 15 minutes.";
    const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
    /** The shell as a user with global role `role` sees it, in a wiki whose hub Tea was delayed `minutes` ago. */
    function renderDelayedFor(minutes: number | null, role: "admin" | "user" = "admin") {
      const tea = fakeHub({ name: "Tea" });
      const delayed = {
        waiting: 1,
        delayed: 1,
        delay_reasons: [{ reason: "embedding provider failed (ConnectionError)", versions: 1 }],
        oldest_delayed_saved_at: minutes === null ? null : minutesAgo(minutes),
        rebuild: null,
      };
      const { api } = signedInFakeApi({
        currentUser: fakeUser({ role }),
        hubs: [tea],
        indexing: minutes === null ? {} : { [tea.id]: delayed },
      });
      renderWithApi(<WikiShellLayout>the page</WikiShellLayout>, api);
    }

    it("is shown to a system administrator once a delay is older than the threshold, and leads to the overview", async () => {
      renderDelayedFor(16);

      const notice = await screen.findByRole("link", { name: new RegExp(NOTICE) });
      expect(notice.getAttribute("href")).toBe("/admin/indexing");
      expect(screen.getByText("the page")).toBeTruthy();
    });

    it("is not shown while the delay is younger than the threshold, nor while nothing is delayed", async () => {
      renderDelayedFor(14);
      expect(await screen.findByText("the page")).toBeTruthy();
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(screen.queryByText(NOTICE)).toBeNull();

      cleanup();
      renderDelayedFor(null);
      expect(await screen.findByText("the page")).toBeTruthy();
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(screen.queryByText(NOTICE)).toBeNull();
    });

    it("is never shown to a user who is not a system administrator", async () => {
      renderDelayedFor(60, "user");

      expect(await screen.findByText("the page")).toBeTruthy();
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(screen.queryByText(NOTICE)).toBeNull();
    });
  });

  it("lets a set-up session sign out", async () => {
    const { api } = renderWithSetUpSession();

    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/login"));
    expect(api.state.currentUser).toBeNull();
  });
});
