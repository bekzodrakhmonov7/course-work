import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { useAsyncAction } from "./use-async-action";

afterEach(cleanup);

/** A promise whose settlement the test controls. */
function deferred<T = void>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useAsyncAction", () => {
  it("is idle before run and reports pending while the action is in flight", async () => {
    const gate = deferred();
    const { result } = renderHook(() => useAsyncAction(() => gate.promise, { fallback: "Failed" }));

    expect(result.current.pending).toBe(false);
    expect(result.current.error).toBe("");

    let outcome: Promise<boolean>;
    act(() => {
      outcome = result.current.run();
    });
    expect(result.current.pending).toBe(true);

    await act(async () => {
      gate.resolve();
      await outcome;
    });
    expect(result.current.pending).toBe(false);
    expect(result.current.error).toBe("");
    await expect(outcome!).resolves.toBe(true);
  });

  it("blocks re-entry while pending and passes arguments through", async () => {
    const gate = deferred();
    const calls: string[] = [];
    const { result } = renderHook(() =>
      useAsyncAction(
        (name: string) => {
          calls.push(name);
          return gate.promise;
        },
        { fallback: "Failed" }
      )
    );

    let first: Promise<boolean>;
    let second: Promise<boolean>;
    act(() => {
      first = result.current.run("one");
      second = result.current.run("two");
    });
    await expect(second!).resolves.toBe(false);
    expect(calls).toEqual(["one"]);

    await act(async () => {
      gate.resolve();
      await first;
    });
    await expect(first!).resolves.toBe(true);
  });

  it("normalises a rejection into a message and resolves false", async () => {
    const { result } = renderHook(() =>
      useAsyncAction(async () => {
        throw new ApiError("Hub name already taken", 409, "conflict");
      }, { fallback: "Failed to create hub" })
    );

    let outcome: Promise<boolean>;
    await act(async () => {
      outcome = result.current.run();
      await outcome;
    });
    await expect(outcome!).resolves.toBe(false);
    expect(result.current.pending).toBe(false);
    expect(result.current.error).toBe("Hub name already taken");
  });

  it("uses the fallback for a rejection without a message", async () => {
    const { result } = renderHook(() =>
      useAsyncAction(async () => {
        throw "nope";
      }, { fallback: "Failed to save" })
    );
    await act(async () => {
      await result.current.run();
    });
    expect(result.current.error).toBe("Failed to save");
  });

  it("clears the error on reset and on the next run", async () => {
    let shouldFail = true;
    const { result } = renderHook(() =>
      useAsyncAction(async () => {
        if (shouldFail) throw new Error("boom");
      }, { fallback: "Failed" })
    );

    await act(async () => {
      await result.current.run();
    });
    expect(result.current.error).toBe("boom");

    act(() => result.current.reset());
    expect(result.current.error).toBe("");

    await act(async () => {
      await result.current.run();
    });
    expect(result.current.error).toBe("boom");

    shouldFail = false;
    await act(async () => {
      await result.current.run();
    });
    expect(result.current.error).toBe("");
  });
});
