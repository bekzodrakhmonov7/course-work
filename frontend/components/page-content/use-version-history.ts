"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "@/components/auth-provider";
import { describeError, type PagePublic, type PageVersionPublic } from "@/lib/api";

export interface UseVersionHistoryOptions {
  hubId: string;
  pageId: string;
  /** Called with the page as the server returns it after a restore. */
  onRestored?: (page: PagePublic) => void;
}

export interface VersionHistoryHandle {
  /** The page's versions, loaded each time the dropdown opens. */
  versions: PageVersionPublic[];
  loading: boolean;
  open: boolean;
  setOpen: (open: boolean) => void;
  /** The version being looked at, or null for the latest. */
  viewing: PageVersionPublic | null;
  /** Look at a version (closes the dropdown); null goes back to the latest. */
  view: (version: PageVersionPublic | null) => void;
  /** Make the viewed version the latest by creating a new version from it. */
  restore: () => Promise<void>;
  restoring: boolean;
  error: string | null;
}

/**
 * Version browsing for one page: which versions exist, which one is being
 * looked at, and restoring it. Context-free apart from the API client, so the
 * caller wires sidebar refreshes through `onRestored`.
 */
export function useVersionHistory({ hubId, pageId, onRestored }: UseVersionHistoryOptions): VersionHistoryHandle {
  const api = useApi();
  const [versions, setVersions] = useState<PageVersionPublic[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpenState] = useState(false);
  const [viewing, setViewing] = useState<PageVersionPublic | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadSeq = useRef(0);
  const onRestoredRef = useRef(onRestored);
  onRestoredRef.current = onRestored;

  // A different page starts from scratch and drops a load still in flight.
  useEffect(() => {
    loadSeq.current++;
    setVersions([]);
    setLoading(false);
    setOpenState(false);
    setViewing(null);
    setRestoring(false);
    setError(null);
  }, [hubId, pageId]);

  // While the dropdown is open, the list reflects the server; a late client
  // (session still being restored) or a reopen loads again.
  useEffect(() => {
    if (!open || !api) return;
    const seq = ++loadSeq.current;
    setLoading(true);
    api.pages
      .versions(hubId, pageId)
      .then((list) => {
        if (seq === loadSeq.current) setVersions(list);
      })
      .catch(() => {
        // The dropdown simply stays empty.
      })
      .finally(() => {
        if (seq === loadSeq.current) setLoading(false);
      });
  }, [open, api, hubId, pageId]);

  const setOpen = useCallback((next: boolean) => setOpenState(next), []);

  const view = useCallback((version: PageVersionPublic | null) => {
    setViewing(version);
    setOpenState(false);
    setError(null);
  }, []);

  const restore = useCallback(async () => {
    if (!api || !viewing || restoring) return;
    setRestoring(true);
    setError(null);
    try {
      const restored = await api.pages.restoreVersion(hubId, pageId, viewing.id);
      setViewing(null);
      setVersions([]);
      onRestoredRef.current?.(restored);
    } catch (err) {
      setError(describeError(err, "Failed to restore version"));
    } finally {
      setRestoring(false);
    }
  }, [api, hubId, pageId, viewing, restoring]);

  return { versions, loading, open, setOpen, viewing, view, restore, restoring, error };
}
