"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useApi } from "@/components/auth-provider";
import type { ApiError, HubPublic } from "@/lib/api";
import { toApiError } from "./hub-provider";

export interface HubListState {
  hubs: HubPublic[];
  status: "loading" | "ready" | "error";
  error: ApiError | null;
  /** Put a hub the user just created at the top of the list. */
  add: (hub: HubPublic) => void;
  refresh: () => Promise<void>;
}

const HubListContext = createContext<HubListState | null>(null);

/** The hubs the signed-in user can see. Shared by the sidebar and the dashboard. */
export function HubListProvider({ children }: { children: ReactNode }) {
  const api = useApi();
  const [hubs, setHubs] = useState<HubPublic[]>([]);
  const [status, setStatus] = useState<HubListState["status"]>("loading");
  const [error, setError] = useState<ApiError | null>(null);

  const refresh = useCallback(async () => {
    if (!api) return;
    setStatus("loading");
    setError(null);
    try {
      setHubs(await api.hubs.list());
      setStatus("ready");
    } catch (err) {
      setError(toApiError(err, "Failed to load hubs"));
      setStatus("error");
    }
  }, [api]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const add = useCallback((hub: HubPublic) => {
    setHubs((prev) => [hub, ...prev.filter((h) => h.id !== hub.id)]);
  }, []);

  const value = useMemo<HubListState>(
    () => ({ hubs, status, error, add, refresh }),
    [hubs, status, error, add, refresh]
  );
  return <HubListContext.Provider value={value}>{children}</HubListContext.Provider>;
}

export function useHubs(): HubListState {
  const ctx = useContext(HubListContext);
  if (!ctx) throw new Error("useHubs must be used within HubListProvider");
  return ctx;
}
