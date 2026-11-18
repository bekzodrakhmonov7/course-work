import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { createFakeApi, fakeUser } from "@/lib/api/fake";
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
  const api = createFakeApi({ users: [nina], requirement: "required" });
  localStorage.setItem("course_work_token", `fake-set-up-token-${nina.id}`);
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
    expect(localStorage.getItem("course_work_token")).toBe(`fake-token-${nina.id}`);
    expect(await api.hubs.list()).toEqual([]);
  });

  it("opens the wiki after a reload while the recovery codes are shown: set-up is done, and the session is ordinary", async () => {
    const { api, nina } = renderWithSetUpSession();

    fireEvent.click(await screen.findByRole("button", { name: BEGIN }));
    fireEvent.change(await screen.findByLabelText("Code"), { target: { value: api.state.authenticatorCode } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await screen.findByRole("list", { name: "Recovery codes" });
    expect(screen.queryByText("the page")).toBeNull();
    expect(localStorage.getItem("course_work_token")).toBe(`fake-token-${nina.id}`);

    // A reload: the page is built anew from what the browser stored.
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

  it("lets a set-up session sign out", async () => {
    renderWithSetUpSession();

    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(localStorage.getItem("course_work_token")).toBeNull();
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/login"));
  });
});
