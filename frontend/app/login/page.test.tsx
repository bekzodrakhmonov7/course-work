import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { createFakeApi, fakeUser } from "@/lib/api/fake";
import { renderWithApi } from "@/test/render-with-api";
import LoginPage from "./page";

const navigation = vi.hoisted(() => ({ query: "" }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(navigation.query),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  navigation.query = "";
});

const LOCKED_OUT =
  "Too many sign-in attempts. Please try again in 15 minutes, or get an email with a link to sign in sooner.";

async function signIn(email: string, password: string) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  const button = screen.getByRole("button", { name: "Sign in" });
  fireEvent.click(button);
  // The button is disabled while the attempt is on its way.
  await waitFor(() => expect(screen.getByRole("button", { name: "Sign in" })).toHaveProperty("disabled", false));
}

describe("LoginPage", () => {
  it("has a 'Forgot password?' link to the form that asks for a reset link", () => {
    renderWithApi(<LoginPage />, createFakeApi());

    expect(screen.getByRole("link", { name: "Forgot password?" }).getAttribute("href")).toBe("/forgot-password");
  });

  it("tells a person who comes from an unlock link that they can sign in again, and nobody else", () => {
    const { unmount } = renderWithApi(<LoginPage />, createFakeApi());
    expect(screen.queryByText("You can sign in again.")).toBeNull();
    unmount();

    navigation.query = "unlocked=1";
    renderWithApi(<LoginPage />, createFakeApi());

    expect(screen.getByRole("status").textContent).toBe("You can sign in again.");
  });

  it("tells a person who comes from resetting their password that they can sign in with it", () => {
    navigation.query = "reset=1";
    renderWithApi(<LoginPage />, createFakeApi());

    expect(screen.getByRole("status").textContent).toBe("Your password was changed. You can sign in now.");
  });

  it("shows the usual error on a failed sign-in, and the lockout message once the address is locked out", async () => {
    const api = createFakeApi({ users: [fakeUser({ email: "nina@example.com" })] });
    renderWithApi(<LoginPage />, api);

    for (let attempt = 1; attempt <= 5; attempt++) {
      await signIn("nina@example.com", "a wrong password");
      expect(screen.getByText("Incorrect email or password")).toBeTruthy();
      expect(screen.queryByText(LOCKED_OUT)).toBeNull();
    }

    // The right password, too late.
    await signIn("nina@example.com", api.state.signInPassword);

    expect(screen.getByText(LOCKED_OUT)).toBeTruthy();
    expect(screen.queryByText("Incorrect email or password")).toBeNull();
    expect(api.state.currentUser).toBeNull();
  });

  describe("the button that asks for an unlock link", () => {
    const CONFIRMATION = "If this address has an account, we've sent a link to it.";
    const emailMeALink = () => screen.getByRole("button", { name: "Email me a link" }) as HTMLButtonElement;
    const wiki = () =>
      createFakeApi({
        users: [
          fakeUser({ email: "active@example.com" }),
          fakeUser({ email: "deactivated@example.com", is_active: false }),
        ],
      });

    afterEach(() => {
      vi.useRealTimers();
    });

    it("is shown on the lockout answer and not on an ordinary failed sign-in", async () => {
      renderWithApi(<LoginPage />, wiki());

      for (let attempt = 1; attempt <= 5; attempt++) {
        await signIn("active@example.com", "a wrong password");
        expect(screen.queryByRole("button", { name: "Email me a link" })).toBeNull();
      }
      await signIn("active@example.com", "a wrong password");

      expect(screen.getByText(LOCKED_OUT)).toBeTruthy();
      expect(emailMeALink().disabled).toBe(false);
      expect(screen.queryByText(CONFIRMATION)).toBeNull();
    });

    it.each(["active@example.com", "deactivated@example.com", "nobody@example.com"])(
      "sends the address typed, %s, shows the same confirmation whatever it is, and rests for a minute",
      async (address) => {
        // Only the minute the button rests is faked; the rest of the page keeps real time.
        vi.useFakeTimers({ shouldAdvanceTime: true });
        const api = wiki();
        renderWithApi(<LoginPage />, api);
        for (let attempt = 1; attempt <= 6; attempt++) await signIn(address, "a wrong password");

        fireEvent.click(emailMeALink());

        expect(await screen.findByText(CONFIRMATION)).toBeTruthy();
        expect(api.state.unlockLinkRequests).toEqual([address]);
        expect(emailMeALink().disabled).toBe(true);
        // The lockout message stays where it was.
        expect(screen.getByText(LOCKED_OUT)).toBeTruthy();

        act(() => {
          vi.advanceTimersByTime(59_000);
        });
        expect(emailMeALink().disabled).toBe(true);
        act(() => {
          vi.advanceTimersByTime(1_000);
        });
        expect(emailMeALink().disabled).toBe(false);
      }
    );

    it("goes away once a sign-in is answered otherwise", async () => {
      const api = wiki();
      renderWithApi(<LoginPage />, api);
      for (let attempt = 1; attempt <= 6; attempt++) await signIn("active@example.com", "a wrong password");
      expect(emailMeALink()).toBeTruthy();

      await signIn("someone-else@example.com", "a wrong password");

      expect(screen.getByText("Incorrect email or password")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Email me a link" })).toBeNull();
    });
  });
});
