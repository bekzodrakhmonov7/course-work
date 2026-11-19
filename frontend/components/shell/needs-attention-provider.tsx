"use client";

import { createContext, useContext, type ReactNode } from "react";
import type { NeedsAttentionEntry } from "@/lib/api";
import { useResource, type ResourceHandle } from "@/components/ui/use-resource";
import { canSeeNeedsAttention } from "@/lib/permissions";
import { useHub } from "./hub-provider";

const NeedsAttentionContext = createContext<ResourceHandle<NeedsAttentionEntry[]> | null>(null);

/**
 * The active hub's "needs attention" list, loaded for its hub administrators only, so that the sidebar's number and
 * the screen are one list: an action on the screen reloads it for both.
 */
export function NeedsAttentionProvider({ children }: { children: ReactNode }) {
  const hub = useHub();
  const hubId = hub.status === "ready" ? hub.hubId : null;
  const list = useResource((api) => api.needsAttention.list(hubId!), [hubId], {
    fallback: "Failed to load the list",
    enabled: hub.status === "ready" && canSeeNeedsAttention(hub.myRole),
  });
  return <NeedsAttentionContext.Provider value={list}>{children}</NeedsAttentionContext.Provider>;
}

/** The active hub's list; `loading` for anyone who does not have it. */
export function useNeedsAttention(): ResourceHandle<NeedsAttentionEntry[]> {
  const ctx = useContext(NeedsAttentionContext);
  if (!ctx) throw new Error("useNeedsAttention must be used within NeedsAttentionProvider");
  return ctx;
}
