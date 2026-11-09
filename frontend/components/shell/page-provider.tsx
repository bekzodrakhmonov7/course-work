"use client";

import { createContext, useCallback, useContext, type ReactNode } from "react";
import type { PagePublic } from "@/lib/api";
import { useResource, type ResourceHandle } from "@/components/ui/use-resource";

/** The page the URL points at, in one of three states. Routes below the page gate only ever see "ready". */
export type PageState = ResourceHandle<PagePublic>;

export interface ActivePage {
  page: PagePublic;
  /** Load the page again. Keeps the old page shown until the new answer arrives. */
  reload: () => Promise<void>;
  /** Swap in the page the API just returned (after a save or a restore) without a round trip. */
  replace: (page: PagePublic) => void;
}

const PageContext = createContext<PageState | null>(null);

/**
 * Owns the active page. Lives in the `[pageId]` layout, keyed by the route
 * params, so the reader and the editor share one load and one error screen.
 */
export function PageProvider({ hubId, pageId, children }: { hubId: string; pageId: string; children: ReactNode }) {
  const resource = useResource((api) => api.pages.get(hubId, pageId), [hubId, pageId], {
    fallback: "Failed to load page",
  });
  return <PageContext.Provider value={resource}>{children}</PageContext.Provider>;
}

/** The active page in whatever state it is in. For the page gate. */
export function usePage(): PageState {
  const ctx = useContext(PageContext);
  if (!ctx) throw new Error("usePage must be used within PageProvider");
  return ctx;
}

/** The active page, guaranteed loaded. Only call below the page gate. */
export function useActivePage(): ActivePage {
  const res = usePage();
  const { setData } = res;
  const replace = useCallback((page: PagePublic) => setData(() => page), [setData]);
  if (res.status !== "ready") {
    throw new Error(`useActivePage called while the page is "${res.status}"; render it below the page gate`);
  }
  return { page: res.data, reload: res.reload, replace };
}
