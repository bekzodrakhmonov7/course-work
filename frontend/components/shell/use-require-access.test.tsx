import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, renderHook } from "@testing-library/react";
import { useRequireAccess } from "./use-require-access";

const replace = vi.fn();
const push = vi.fn();
// One router object for the whole test, as Next's useRouter() is stable across renders.
const router = { push, replace, back: vi.fn() };
vi.mock("next/navigation", () => ({
  useRouter: () => router,
}));

afterEach(() => {
  cleanup();
  replace.mockClear();
  push.mockClear();
});

describe("useRequireAccess", () => {
  it("answers true and does not navigate when access is allowed", () => {
    const { result } = renderHook(() => useRequireAccess(true, "/dashboard"));

    expect(result.current).toBe(true);
    expect(replace).not.toHaveBeenCalled();
    expect(push).not.toHaveBeenCalled();
  });

  it("answers false and replaces the route once when access is denied", () => {
    const { result, rerender } = renderHook(() => useRequireAccess(false, "/dashboard"));
    rerender();

    expect(result.current).toBe(false);
    expect(replace).toHaveBeenCalledTimes(1);
    expect(replace).toHaveBeenCalledWith("/dashboard");
    expect(push).not.toHaveBeenCalled();
  });

  it("stops redirecting once access becomes allowed", () => {
    const { result, rerender } = renderHook(({ allowed }) => useRequireAccess(allowed, "/hubs/h1"), {
      initialProps: { allowed: false },
    });
    expect(replace).toHaveBeenCalledTimes(1);

    rerender({ allowed: true });

    expect(result.current).toBe(true);
    expect(replace).toHaveBeenCalledTimes(1);
  });
});
