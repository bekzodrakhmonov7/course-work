import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { createFakeApi, fakeUser } from "@/lib/api/fake";
import { renderWithApi } from "@/test/render-with-api";
import ForgotPasswordPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const CONFIRMATION = "If this email address belongs to a user, we have sent it a link to set a new password.";

const wiki = () =>
  createFakeApi({
    users: [
      fakeUser({ email: "active@example.com" }),
      fakeUser({ email: "deactivated@example.com", is_active: false }),
    ],
  });

const emailField = () => screen.getByLabelText("Email") as HTMLInputElement;
const submit = () => fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));

describe("ForgotPasswordPage", () => {
  it.each(["active@example.com", "deactivated@example.com", "nobody@example.com"])(
    "asks for a reset link for %s and shows the same confirmation whatever the address",
    async (address) => {
      const api = wiki();
      renderWithApi(<ForgotPasswordPage />, api);

      fireEvent.change(emailField(), { target: { value: `  ${address} ` } });
      submit();

      expect(await screen.findByText(CONFIRMATION)).toBeTruthy();
      expect(api.state.passwordResetRequests).toEqual([address]);
      // The form is gone, and nothing on the page names the address or says whether it belongs to a user.
      expect(screen.queryByLabelText("Email")).toBeNull();
      expect(document.body.textContent).not.toContain(address);
    }
  );

  it("asks for nothing when no address was entered", async () => {
    const api = wiki();
    renderWithApi(<ForgotPasswordPage />, api);

    submit();

    expect(await screen.findByText("Email is required")).toBeTruthy();
    expect(api.state.passwordResetRequests).toEqual([]);
  });

  it("leads back to the sign-in page", () => {
    renderWithApi(<ForgotPasswordPage />, wiki());

    expect(screen.getByRole("link", { name: "Back to sign in" }).getAttribute("href")).toBe("/login");
  });
});
