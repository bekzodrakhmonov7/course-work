import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { AuthProvider } from "@/components/auth-provider";
import { ApiError, type ApiClient, type UserPublic } from "@/lib/api";
import { createFakeApi, fakeUser, type FakeApi } from "@/lib/api/fake";
import { signedInFakeApi } from "@/test/render-with-api";
import { useResource } from "./use-resource";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

/** A promise whose settlement the test controls. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

/** The hook reads the client from AuthProvider, exactly as a page does. */
function withApi(api: FakeApi) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <AuthProvider client={api}>{children}</AuthProvider>;
  };
}

/** Let pending promises and effects settle without resolving any gate. */
const flush = () => act(async () => {});

describe("useResource", () => {
  // Rule 1 — loading → ready / error.
  it("starts loading and reports ready with the loaded data", async () => {
    const { api, user } = signedInFakeApi({
      currentUser: fakeUser({ email: "root@example.com", role: "admin" }),
      users: [fakeUser({ email: "a@example.com" })],
    });
    const { result } = renderHook(
      () => useResource((client) => client.users.list(), [], { fallback: "Failed to load users" }),
      { wrapper: withApi(api) }
    );

    expect(result.current.status).toBe("loading");
    expect(result.current.data).toBeNull();
    expect(result.current.error).toBeNull();

    await waitFor(() => expect(result.current.status).toBe("ready"));
    expect(result.current.data?.map((u: UserPublic) => u.email)).toEqual([user.email, "a@example.com"]);
    expect(result.current.error).toBeNull();
  });

  it("passes an ApiError through unchanged", async () => {
    const { api } = signedInFakeApi();
    const { result } = renderHook(
      () => useResource((client) => client.pages.get("missing", "missing"), [], { fallback: "Failed to load page" }),
      { wrapper: withApi(api) }
    );

    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.error).toBeInstanceOf(ApiError);
    expect(result.current.error?.kind).toBe("not_found");
    expect(result.current.error?.message).toBe("Page not found");
    expect(result.current.data).toBeNull();
  });

  it("wraps any other rejection in an ApiError, using the fallback when it carries no text", async () => {
    const { api } = signedInFakeApi();
    const { result } = renderHook(
      () =>
        useResource(
          async () => {
            throw "nope";
          },
          [],
          { fallback: "Failed to load users" }
        ),
      { wrapper: withApi(api) }
    );

    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.error).toBeInstanceOf(ApiError);
    expect(result.current.error?.message).toBe("Failed to load users");
    expect(result.current.error?.kind).toBe("unknown");
    expect(result.current.error?.status).toBe(0);
  });

  // Rule 2 — a new run takes a new ticket; a stale answer is dropped.
  it("drops the answer of a load whose deps changed before it settled", async () => {
    const { api } = signedInFakeApi();
    const gates = new Map<string, ReturnType<typeof deferred<string>>>();
    const { result, rerender } = renderHook(
      ({ pageId }: { pageId: string }) =>
        useResource(
          () => {
            const gate = deferred<string>();
            gates.set(pageId, gate);
            return gate.promise;
          },
          [pageId],
          { fallback: "Failed to load page" }
        ),
      { initialProps: { pageId: "a" }, wrapper: withApi(api) }
    );

    await waitFor(() => expect(gates.has("a")).toBe(true));
    rerender({ pageId: "b" });
    expect(gates.has("b")).toBe(true);
    expect(result.current.status).toBe("loading");

    // Page A answers late: nothing may change.
    await act(async () => gates.get("a")!.resolve("page A"));
    expect(result.current.status).toBe("loading");
    expect(result.current.data).toBeNull();

    await act(async () => gates.get("b")!.resolve("page B"));
    expect(result.current.status).toBe("ready");
    expect(result.current.data).toBe("page B");
  });

  it("reload takes a new ticket and keeps the old data until the new answer arrives", async () => {
    const { api } = signedInFakeApi();
    const gates: ReturnType<typeof deferred<number>>[] = [];
    const { result } = renderHook(
      () =>
        useResource(
          () => {
            const gate = deferred<number>();
            gates.push(gate);
            return gate.promise;
          },
          [],
          { fallback: "Failed to load" }
        ),
      { wrapper: withApi(api) }
    );

    await waitFor(() => expect(gates).toHaveLength(1));
    await act(async () => gates[0].resolve(1));
    expect(result.current.data).toBe(1);

    // Two reloads back to back: only the last one's answer counts.
    act(() => {
      void result.current.reload();
      void result.current.reload();
    });
    expect(gates).toHaveLength(3);
    expect(result.current.status).toBe("ready");
    expect(result.current.data).toBe(1);

    await act(async () => gates[1].resolve(2));
    expect(result.current.data).toBe(1);

    await act(async () => gates[2].resolve(3));
    expect(result.current.status).toBe("ready");
    expect(result.current.data).toBe(3);

    // A reload that fails surfaces the error.
    act(() => void result.current.reload());
    await act(async () => gates[3].reject(new ApiError("Server error", 500)));
    expect(result.current.status).toBe("error");
    expect(result.current.error?.kind).toBe("server");
    expect(result.current.data).toBeNull();
  });

  // Rule 3 — `load` is read through a ref.
  it("does not restart when the load closure changes; reload() uses the newest closure", async () => {
    const { api } = signedInFakeApi();
    let calls = 0;
    const { result, rerender } = renderHook(
      ({ label }: { label: string }) =>
        useResource(
          async () => {
            calls++;
            return label;
          },
          [],
          { fallback: "Failed" }
        ),
      { initialProps: { label: "one" }, wrapper: withApi(api) }
    );

    await waitFor(() => expect(result.current.data).toBe("one"));
    expect(calls).toBe(1);

    rerender({ label: "two" });
    await flush();
    expect(calls).toBe(1);
    expect(result.current.data).toBe("one");

    await act(async () => {
      await result.current.reload();
    });
    expect(calls).toBe(2);
    expect(result.current.data).toBe("two");
  });

  // Rule 4 — the client and `enabled` gate the run.
  it("stays loading without calling load until the session hands over a client", async () => {
    let calls = 0;
    const load = async (_client: ApiClient) => {
      calls++;
      return "ok";
    };

    // No session: who-am-I answers 401, and AuthProvider never produces a client.
    const anonymous = createFakeApi();
    const first = renderHook(() => useResource(load, [], { fallback: "Failed" }), { wrapper: withApi(anonymous) });
    await flush();
    expect(first.result.current.status).toBe("loading");
    expect(calls).toBe(0);
    first.unmount();

    // A session: the client appears once AuthProvider has learnt whose it is.
    const { api } = signedInFakeApi();
    const second = renderHook(() => useResource(load, [], { fallback: "Failed" }), { wrapper: withApi(api) });
    expect(second.result.current.status).toBe("loading");
    expect(calls).toBe(0);
    await waitFor(() => expect(second.result.current.status).toBe("ready"));
    expect(calls).toBe(1);
    expect(second.result.current.data).toBe("ok");
  });

  it("does not call load while enabled is false and runs once it becomes true", async () => {
    const { api } = signedInFakeApi();
    let calls = 0;
    const { result, rerender } = renderHook(
      ({ enabled }: { enabled: boolean }) =>
        useResource(
          async () => {
            calls++;
            return "ok";
          },
          [],
          { fallback: "Failed", enabled }
        ),
      { initialProps: { enabled: false }, wrapper: withApi(api) }
    );

    await flush();
    expect(result.current.status).toBe("loading");
    expect(calls).toBe(0);

    rerender({ enabled: true });
    await waitFor(() => expect(result.current.status).toBe("ready"));
    expect(calls).toBe(1);
  });

  // Rule 5 — setData edits locally, only while ready.
  it("setData updates data only while ready", async () => {
    const { api } = signedInFakeApi();
    const gate = deferred<string[]>();
    const { result } = renderHook(() => useResource(() => gate.promise, [], { fallback: "Failed" }), {
      wrapper: withApi(api),
    });

    await flush();
    act(() => result.current.setData(() => ["too early"]));
    expect(result.current.status).toBe("loading");
    expect(result.current.data).toBeNull();

    await act(async () => gate.resolve(["a"]));
    act(() => result.current.setData((current) => [...current, "b"]));
    expect(result.current.status).toBe("ready");
    expect(result.current.data).toEqual(["a", "b"]);
  });
});
