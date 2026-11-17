import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import { createFakeApi } from "@/lib/api/fake";
import { renderWithApi } from "@/test/render-with-api";
import LoginPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("LoginPage", () => {
  it("has a 'Forgot password?' link to the form that asks for a reset link", () => {
    renderWithApi(<LoginPage />, createFakeApi());

    expect(screen.getByRole("link", { name: "Forgot password?" }).getAttribute("href")).toBe("/forgot-password");
  });
});
