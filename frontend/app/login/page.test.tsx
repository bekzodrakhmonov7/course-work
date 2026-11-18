import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { createFakeApi, fakeUser } from "@/lib/api/fake";
import { renderWithApi } from "@/test/render-with-api";
import LoginPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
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
});
