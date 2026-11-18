import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import { createFakeApi } from "@/lib/api/fake";
import { renderWithApi } from "@/test/render-with-api";
import LoginPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("nobody registers themselves", () => {
  it("the sign-in page offers no registration", () => {
    renderWithApi(<LoginPage />, createFakeApi());

    expect(screen.getByRole("button", { name: /sign in$/i })).toBeTruthy();
    expect(screen.queryByText(/register|don't have an account/i)).toBeNull();
    const links = screen.queryAllByRole("link").map((link) => link.getAttribute("href"));
    expect(links).not.toContain("/register");
  });

  it("there is no registration page", () => {
    expect(existsSync(resolve(__dirname, "../register"))).toBe(false);
  });
});
