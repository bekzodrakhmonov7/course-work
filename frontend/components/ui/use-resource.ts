"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "@/components/auth-provider";
import { toApiError, type ApiClient, type ApiError } from "@/lib/api";

/** One remote read in one of three states. */
export type Resource<T> =
  | { status: "loading"; data: null; error: null }
  | { status: "ready"; data: T; error: null }
  | { status: "error"; data: null; error: ApiError };

export interface ResourceOptions {
  /** Message shown when the rejection carries no usable text. */
  fallback: string;
  /** `false` keeps the resource `loading` without calling `load` (e.g. a route param is still missing). */
  enabled?: boolean;
}

export interface ResourceActions<T> {
  /** Load again (same ticket discipline). Keeps the old data until the new answer arrives. */
  reload: () => Promise<void>;
  /** Local edit after a create/update/restore without a round trip. No-op unless ready. */
  setData: (updater: (current: T) => T) => void;
}

/** What a caller renders from: narrow on `status` and `data` / `error` follow. */
export type ResourceHandle<T> = Resource<T> & ResourceActions<T>;

const LOADING: Resource<never> = { status: "loading", data: null, error: null };

/**
 * One `api.*` read → one load-state machine: `loading`/`ready`/`error`,
 * the thrown value normalised through `toApiError`, and a ticket per run so a
 * late answer can never overwrite a newer one.
 *
 * The read twin of `useAsyncAction`. Callers keep only *what* to load and the
 * three render branches; the hook owns everything the pages used to copy
 * (`loading`, `loadError`, the `finally`, and the stale guard none of them had).
 *
 * Runs start when the session hands over a client, when `deps` change, and on
 * `reload()`. `load` and `fallback` are read through a ref, so a new closure on
 * re-render never restarts a load. A deps change resets to `loading` (the old
 * data would belong to another resource); `reload()` keeps the old data shown.
 */
export function useResource<T>(
  load: (api: ApiClient) => Promise<T>,
  deps: readonly unknown[],
  { fallback, enabled = true }: ResourceOptions
): ResourceHandle<T> {
  const api = useApi();
  const [state, setState] = useState<Resource<T>>(LOADING);
  // Every run gets a ticket; a response whose ticket is stale is dropped.
  const ticketRef = useRef(0);
  const loadRef = useRef({ load, fallback });
  loadRef.current = { load, fallback };

  const run = useCallback(
    async (client: ApiClient) => {
      const ticket = ++ticketRef.current;
      try {
        const data = await loadRef.current.load(client);
        if (ticketRef.current !== ticket) return;
        setState({ status: "ready", data, error: null });
      } catch (err) {
        if (ticketRef.current !== ticket) return;
        setState({ status: "error", data: null, error: toApiError(err, loadRef.current.fallback) });
      }
    },
    []
  );

  useEffect(() => {
    // Invalidate whatever is in flight even when this run cannot start.
    ticketRef.current++;
    setState(LOADING);
    if (!api || !enabled) return;
    void run(api);
    // `deps` is the caller's identity of the resource; `load` is deliberately not a dep.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, enabled, run, ...deps]);

  const reload = useCallback(async () => {
    if (!api || !enabled) return;
    await run(api);
  }, [api, enabled, run]);

  const setData = useCallback((updater: (current: T) => T) => {
    setState((s) => (s.status === "ready" ? { ...s, data: updater(s.data) } : s));
  }, []);

  return { ...state, reload, setData };
}
