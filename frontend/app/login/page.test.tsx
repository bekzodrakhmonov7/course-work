import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { useAuth } from "@/components/auth-provider";
import { createFakeApi, fakeUser } from "@/lib/api/fake";
import { ApiError, LOCKOUT } from "@/lib/api/errors";
import { renderWithApi } from "@/test/render-with-api";
import LoginPage from "./page";

const navigation = vi.hoisted(() => ({ query: "", push: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: navigation.push, replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(navigation.query),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  navigation.query = "";
  navigation.push.mockClear();
});

const LOCKED_OUT =
  "Too many sign-in attempts. Please try again in 15 minutes, or get an email with a link to sign in sooner.";
/** The server's answer to a sign-in while the address is locked out. */
const lockout = () => new ApiError(LOCKED_OUT, 429, undefined, { code: LOCKOUT });
/** The server's answer to a sign-in with a wrong code from the authenticator or a wrong recovery code. */
const wrongCode = () => new ApiError("That code is not correct.", 401, undefined, { code: "wrong_code" });
/** A code from the authenticator. */
const CODE = "123456";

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

    await signIn("nina@example.com", "a wrong password");
    expect(screen.getByText("Incorrect email or password")).toBeTruthy();
    expect(screen.queryByText(LOCKED_OUT)).toBeNull();

    api.refuse("auth.signIn", lockout());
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
      const api = wiki();
      renderWithApi(<LoginPage />, api);

      await signIn("active@example.com", "a wrong password");
      expect(screen.queryByRole("button", { name: "Email me a link" })).toBeNull();
      api.refuse("auth.signIn", lockout());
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
        api.refuse("auth.signIn", lockout());
        await signIn(address, "a wrong password");

        fireEvent.click(emailMeALink());

        expect(await screen.findByText(CONFIRMATION)).toBeTruthy();
        expect(api.state.unlockLinkRequests).toEqual([address]);
        expect(emailMeALink().disabled).toBe(true);
        // The lockout message stays where it was.
        expect(screen.getByText(LOCKED_OUT)).toBeTruthy();

        // The minute starts in an effect; under load it may not have run yet, so let it before the clock moves.
        await act(async () => {});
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
      api.refuse("auth.signIn", lockout());
      await signIn("active@example.com", "a wrong password");
      expect(emailMeALink()).toBeTruthy();
      api.allow("auth.signIn");

      await signIn("someone-else@example.com", "a wrong password");

      expect(screen.getByText("Incorrect email or password")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Email me a link" })).toBeNull();
    });
  });

  describe("for a user who has an authenticator", () => {
    const WRONG_CODE = "That code is not correct.";
    const wiki = () => createFakeApi({ users: [fakeUser({ email: "nina@example.com", has_authenticator: true })] });

    async function enterCode(code: string) {
      fireEvent.change(screen.getByLabelText("Code"), { target: { value: code } });
      fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
      await waitFor(() => {
        const button = screen.queryByRole("button", { name: "Sign in" });
        if (button) expect(button).toHaveProperty("disabled", false);
      });
    }

    it("shows no code field before the password was accepted, nor after a wrong password", async () => {
      renderWithApi(<LoginPage />, wiki());
      expect(screen.queryByLabelText("Code")).toBeNull();

      await signIn("nina@example.com", "a wrong password");

      expect(screen.getByText("Incorrect email or password")).toBeTruthy();
      expect(screen.queryByLabelText("Code")).toBeNull();
    });

    it("shows the code step after the right password, then sends address, password and code together", async () => {
      const api = wiki();
      const sent = vi.spyOn(api.auth, "signIn");
      renderWithApi(<LoginPage />, api);

      await signIn("nina@example.com", api.state.signInPassword);

      expect(screen.getByLabelText("Code")).toBeTruthy();
      expect(screen.getByText("Enter the code from your authenticator.")).toBeTruthy();
      // The step asks for the code and nothing else, and being asked is not an error.
      expect(screen.queryByLabelText("Password")).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
      expect(api.state.currentUser).toBeNull();

      await enterCode(CODE);

      expect(sent.mock.calls.at(-1)).toEqual([
        {
          email: "nina@example.com",
          password: api.state.signInPassword,
          code: CODE,
          remember_browser: false,
        },
      ]);
      await waitFor(() => expect(api.state.currentUser?.email).toBe("nina@example.com"));
    });

    it("shows 'That code is not correct.' on a wrong code and stays on the code step", async () => {
      const api = wiki();
      renderWithApi(<LoginPage />, api);
      await signIn("nina@example.com", api.state.signInPassword);
      api.refuse("auth.signIn", wrongCode());

      await enterCode("000000");

      expect(screen.getByText(WRONG_CODE)).toBeTruthy();
      expect(screen.getByLabelText("Code")).toBeTruthy();
      expect(api.state.currentUser).toBeNull();
    });

    it("shows the lockout message, with the button for a link, once wrong codes have closed the address", async () => {
      const api = wiki();
      renderWithApi(<LoginPage />, api);
      await signIn("nina@example.com", api.state.signInPassword);
      api.refuse("auth.signIn", lockout());

      await enterCode(CODE);

      expect(screen.getByText(LOCKED_OUT)).toBeTruthy();
      expect(screen.queryByText(WRONG_CODE)).toBeNull();
      expect(screen.getByRole("button", { name: "Email me a link" })).toBeTruthy();
      expect(api.state.currentUser).toBeNull();
    });

    describe("with a recovery code", () => {
      const RECOVERY_CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];
      const USE_A_RECOVERY_CODE = "Use a recovery code instead";

      /** The wiki with Nina's recovery codes, and the page on the code step. */
      async function onTheCodeStep() {
        const nina = fakeUser({ email: "nina@example.com", has_authenticator: true });
        const api = createFakeApi({ users: [nina], recoveryCodes: { [nina.id]: [...RECOVERY_CODES] } });
        renderWithApi(<LoginPage />, api);
        await signIn("nina@example.com", api.state.signInPassword);
        return api;
      }

      async function enterRecoveryCode(code: string) {
        fireEvent.change(screen.getByLabelText("Recovery code"), { target: { value: code } });
        fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
      }

      it("swaps to the recovery-code field and back, emptying the field on the way", async () => {
        await onTheCodeStep();
        fireEvent.change(screen.getByLabelText("Code"), { target: { value: "123" } });

        fireEvent.click(screen.getByRole("button", { name: USE_A_RECOVERY_CODE }));

        expect((screen.getByLabelText("Recovery code") as HTMLInputElement).value).toBe("");
        expect(screen.queryByLabelText("Code")).toBeNull();
        expect(screen.queryByText("Enter the code from your authenticator.")).toBeNull();
        expect(screen.queryByRole("button", { name: USE_A_RECOVERY_CODE })).toBeNull();

        fireEvent.click(screen.getByRole("button", { name: "Use a code from your authenticator instead" }));

        expect(screen.getByLabelText("Code")).toBeTruthy();
        expect(screen.queryByLabelText("Recovery code")).toBeNull();
        expect(screen.getByRole("button", { name: USE_A_RECOVERY_CODE })).toBeTruthy();
      });

      it("signs in, says how many recovery codes are left, and goes on when the person says so", async () => {
        const api = await onTheCodeStep();
        const sent = vi.spyOn(api.auth, "signIn");
        fireEvent.click(screen.getByRole("button", { name: USE_A_RECOVERY_CODE }));

        await enterRecoveryCode(RECOVERY_CODES[0]);

        expect(await screen.findByText("You signed in with a recovery code. 1 recovery code is left.")).toBeTruthy();
        expect(sent.mock.calls.at(-1)).toEqual([
          {
            email: "nina@example.com",
            password: api.state.signInPassword,
            code: RECOVERY_CODES[0],
            remember_browser: false,
          },
        ]);
        expect(api.state.currentUser?.email).toBe("nina@example.com");
        // The person reads the number before the page moves on.
        expect(navigation.push).not.toHaveBeenCalled();

        fireEvent.click(screen.getByRole("button", { name: "Continue" }));

        expect(navigation.push).toHaveBeenCalledWith("/dashboard");
      });

      it("says how many are left also when the recovery code was typed into the field for the authenticator's code", async () => {
        await onTheCodeStep();

        await enterCode(RECOVERY_CODES[1]);

        expect(await screen.findByText("You signed in with a recovery code. 1 recovery code is left.")).toBeTruthy();
        expect(navigation.push).not.toHaveBeenCalled();
      });

      it("shows 'That code is not correct.' on a wrong recovery code and stays on the recovery-code field", async () => {
        const api = await onTheCodeStep();
        fireEvent.click(screen.getByRole("button", { name: USE_A_RECOVERY_CODE }));
        api.refuse("auth.signIn", wrongCode());

        await enterRecoveryCode("ZZZZ-ZZZZ-ZZZZ-ZZZZ");

        expect(await screen.findByText(WRONG_CODE)).toBeTruthy();
        expect(screen.getByLabelText("Recovery code")).toBeTruthy();
        expect(api.state.currentUser).toBeNull();
      });
    });

    describe("the box that has the browser remembered", () => {
      const BOX = "Don't ask for a code in this browser for 7 days";
      const KEY = "course_work_remembered_browser:nina@example.com";
      const box = () => screen.getByLabelText(BOX) as HTMLInputElement;

      function SignOut() {
        const { signOut } = useAuth();
        return <button onClick={() => void signOut()}>Sign out</button>;
      }

      it("is unticked on the code step, and hidden for a recovery code", async () => {
        const api = wiki();
        renderWithApi(<LoginPage />, api);
        expect(screen.queryByLabelText(BOX)).toBeNull();

        await signIn("nina@example.com", api.state.signInPassword);
        expect(box().checked).toBe(false);

        fireEvent.click(box());
        fireEvent.click(screen.getByRole("button", { name: "Use a recovery code instead" }));
        expect(screen.queryByLabelText(BOX)).toBeNull();

        // Unticked every time it is shown.
        fireEvent.click(screen.getByRole("button", { name: "Use a code from your authenticator instead" }));
        expect(box().checked).toBe(false);
      });

      it("says the period a system administrator set", async () => {
        const api = wiki();
        api.state.rememberedBrowserDays = 14;
        renderWithApi(<LoginPage />, api);
        await signIn("nina@example.com", api.state.signInPassword);

        expect(screen.getByLabelText("Don't ask for a code in this browser for 14 days")).toBeTruthy();
        expect(screen.queryByLabelText(BOX)).toBeNull();

        // The period is asked again with each sign-in.
        api.state.rememberedBrowserDays = 1;
        fireEvent.click(screen.getByRole("button", { name: "Back" }));
        await signIn("nina@example.com", api.state.signInPassword);

        expect(screen.getByLabelText("Don't ask for a code in this browser for 1 day")).toBeTruthy();
      });

      it("is absent while remembering is switched off, and nothing is asked to be remembered", async () => {
        const api = wiki();
        api.state.rememberedBrowserDays = null;
        const sent = vi.spyOn(api.auth, "signIn");
        renderWithApi(<LoginPage />, api);
        await signIn("nina@example.com", api.state.signInPassword);

        expect(screen.getByLabelText("Code")).toBeTruthy();
        expect(screen.queryByLabelText(/Don't ask for a code/)).toBeNull();

        await enterCode(CODE);

        await waitFor(() => expect(api.state.currentUser?.email).toBe("nina@example.com"));
        expect(sent.mock.calls.at(-1)?.[0]).toMatchObject({ remember_browser: false, remembered_browser_token: undefined });
        expect(localStorage.getItem(KEY)).toBeNull();
      });

      it("left unticked, has nothing remembered", async () => {
        const api = wiki();
        renderWithApi(<LoginPage />, api);
        await signIn("nina@example.com", api.state.signInPassword);

        await enterCode(CODE);

        await waitFor(() => expect(api.state.currentUser?.email).toBe("nina@example.com"));
        expect(localStorage.getItem(KEY)).toBeNull();
        expect(api.state.rememberedBrowsers).toEqual({});
      });

      it("ticked, has the token kept under the address, through signing out, and sent at the next sign-in for it", async () => {
        const api = wiki();
        const sent = vi.spyOn(api.auth, "signIn");
        renderWithApi(
          <>
            <LoginPage />
            <SignOut />
          </>,
          api
        );
        await signIn("nina@example.com", api.state.signInPassword);
        // No token yet: none is sent.
        expect(sent.mock.calls.at(-1)?.[0]).toMatchObject({ remember_browser: false, remembered_browser_token: undefined });

        fireEvent.click(box());
        await enterCode(CODE);

        await waitFor(() => expect(api.state.currentUser?.email).toBe("nina@example.com"));
        const token = localStorage.getItem(KEY);
        expect(token).toBeTruthy();
        expect(sent.mock.calls.at(-1)?.[0]).toMatchObject({ remember_browser: true, remembered_browser_token: undefined });

        fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
        await waitFor(() => expect(api.state.currentUser).toBeNull());
        expect(localStorage.getItem(KEY)).toBe(token);

        // The address typed in another letter case is the same address.
        fireEvent.click(screen.getByRole("button", { name: "Back" }));
        await signIn("Nina@Example.com", api.state.signInPassword);

        expect(sent.mock.calls.at(-1)).toEqual([
          {
            email: "Nina@Example.com",
            password: api.state.signInPassword,
            remember_browser: false,
            remembered_browser_token: token,
          },
        ]);
        expect(screen.queryByLabelText("Code")).toBeNull();
        await expect(sent.mock.results.at(-1)?.value).resolves.toMatchObject({ user: { email: "nina@example.com" } });
      });

      it("ticked before swapping to a recovery code, has nothing remembered", async () => {
        const nina = fakeUser({ email: "nina@example.com", has_authenticator: true });
        const api = createFakeApi({ users: [nina], recoveryCodes: { [nina.id]: ["AAAA-BBBB-CCCC-DDDD"] } });
        renderWithApi(<LoginPage />, api);
        await signIn("nina@example.com", api.state.signInPassword);
        fireEvent.click(box());
        fireEvent.click(screen.getByRole("button", { name: "Use a recovery code instead" }));

        fireEvent.change(screen.getByLabelText("Recovery code"), { target: { value: "AAAA-BBBB-CCCC-DDDD" } });
        fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

        await waitFor(() => expect(api.state.currentUser?.email).toBe("nina@example.com"));
        expect(localStorage.getItem(KEY)).toBeNull();
        expect(api.state.rememberedBrowsers).toEqual({});
      });
    });

    it("goes back to the address and the password", async () => {
      const api = wiki();
      renderWithApi(<LoginPage />, api);
      await signIn("nina@example.com", api.state.signInPassword);

      fireEvent.click(screen.getByRole("button", { name: "Back" }));

      expect(screen.queryByLabelText("Code")).toBeNull();
      expect(screen.getByLabelText("Password")).toBeTruthy();
    });
  });
});
