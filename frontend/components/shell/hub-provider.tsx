"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useApi } from "@/components/auth-provider";
import { toApiError, type ApiError, type HubRead, type MyHubRole, type PagePublic } from "@/lib/api";

/** How often a hub without its embedding model is read again, so that questions return on their own once the model
 * is available again. */
export const HUB_CHECK_MS = 15_000;

/** The hub the URL points at, in one of four states. Pages below the hub gate only ever see "ready". */
export type HubState =
  | { status: "idle" }
  | { status: "loading"; hubId: string }
  | ReadyHubState
  | { status: "error"; hubId: string; error: ApiError; retry: () => void };

export interface ReadyHubState {
  status: "ready";
  hubId: string;
  hub: HubRead;
  pages: PagePublic[];
  /** Raw role answer. Ask `@/lib/permissions` (or `useHubPermissions()`) what it allows. */
  myRole: MyHubRole;
  /** Refetch the page list after a page was created, renamed, deleted or restored. Keeps the old list on failure. */
  refreshPages: () => Promise<void>;
  /**
   * Read the hub again, as when it may have lost its embedding model. Keeps the old hub on failure. Done on its own
   * every `HUB_CHECK_MS` while the hub is without its embedding model.
   */
  refreshHub: () => Promise<void>;
}

type Loaded =
  | { status: "idle" }
  | { status: "loading"; hubId: string }
  | { status: "ready"; hubId: string; hub: HubRead; pages: PagePublic[]; myRole: MyHubRole }
  | { status: "error"; hubId: string; error: ApiError };

const HubContext = createContext<HubState | null>(null);

/**
 * Owns the active hub: the hub itself, its page list and the signed-in
 * user's role in it. Lives in the shell, keyed by the `hubId` route param,
 * so the sidebar and every hub page share one load.
 */
export function HubProvider({ hubId, children }: { hubId: string | null; children: ReactNode }) {
  const api = useApi();
  const [state, setState] = useState<Loaded>({ status: "idle" });
  const [attempt, setAttempt] = useState(0);
  // Every load gets a ticket; a response whose ticket is stale is dropped.
  const ticketRef = useRef(0);

  useEffect(() => {
    const ticket = ++ticketRef.current;
    if (!api || !hubId) {
      setState({ status: "idle" });
      return;
    }
    setState({ status: "loading", hubId });
    Promise.all([api.hubs.get(hubId), api.pages.list(hubId), api.hubs.myRole(hubId)])
      .then(([hub, pages, myRole]) => {
        if (ticketRef.current !== ticket) return;
        setState({ status: "ready", hubId, hub, pages, myRole });
      })
      .catch((err: unknown) => {
        if (ticketRef.current !== ticket) return;
        setState({ status: "error", hubId, error: toApiError(err, "Failed to load hub") });
      });
  }, [api, hubId, attempt]);

  const refreshPages = useCallback(async () => {
    if (!api || !hubId) return;
    const ticket = ticketRef.current;
    try {
      const pages = await api.pages.list(hubId);
      if (ticketRef.current !== ticket) return;
      setState((s) => (s.status === "ready" && s.hubId === hubId ? { ...s, pages } : s));
    } catch (err) {
      console.error("Failed to refresh pages:", err);
    }
  }, [api, hubId]);

  const refreshHub = useCallback(async () => {
    if (!api || !hubId) return;
    const ticket = ticketRef.current;
    try {
      const hub = await api.hubs.get(hubId);
      if (ticketRef.current !== ticket) return;
      setState((s) => (s.status === "ready" && s.hubId === hubId ? { ...s, hub } : s));
    } catch (err) {
      console.error("Failed to refresh the hub:", err);
    }
  }, [api, hubId]);

  const withoutEmbeddingModel = state.status === "ready" && state.hub.without_embedding_model;
  useEffect(() => {
    if (!withoutEmbeddingModel) return;
    const timer = setInterval(() => void refreshHub(), HUB_CHECK_MS);
    return () => clearInterval(timer);
  }, [withoutEmbeddingModel, refreshHub]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  const value = useMemo<HubState>(() => {
    switch (state.status) {
      case "ready":
        return { ...state, refreshPages, refreshHub };
      case "error":
        return { ...state, retry };
      default:
        return state;
    }
  }, [state, refreshPages, refreshHub, retry]);

  return <HubContext.Provider value={value}>{children}</HubContext.Provider>;
}

/** The active hub in whatever state it is in. For the sidebar and the hub gate. */
export function useHub(): HubState {
  const ctx = useContext(HubContext);
  if (!ctx) throw new Error("useHub must be used within HubProvider");
  return ctx;
}

/** The active hub, guaranteed loaded. Only call below the hub gate. */
export function useActiveHub(): ReadyHubState {
  const hub = useHub();
  if (hub.status !== "ready") {
    throw new Error(`useActiveHub called while the hub is "${hub.status}"; render it below the hub gate`);
  }
  return hub;
}
