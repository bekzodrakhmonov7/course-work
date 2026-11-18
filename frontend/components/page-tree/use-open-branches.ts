"use client";

import { useCallback, useState } from "react";

/**
 * Which branches of a page tree are open, held in memory by whoever draws the tree: the sidebar keeps its own, a
 * picker its own. `initial` gives the branches open at first.
 */
export function useOpenBranches(initial: () => Iterable<string> = () => []) {
  const [openBranches, setOpenBranches] = useState(() => new Set(initial()));

  const toggle = useCallback((pageId: string) => {
    setOpenBranches((prev) => {
      const next = new Set(prev);
      if (next.has(pageId)) next.delete(pageId);
      else next.add(pageId);
      return next;
    });
  }, []);

  /** Opens these branches as well, leaving the others as they are. */
  const open = useCallback((pageIds: Iterable<string>) => {
    setOpenBranches((prev) => new Set([...prev, ...pageIds]));
  }, []);

  const isOpen = useCallback((pageId: string) => openBranches.has(pageId), [openBranches]);

  return { isOpen, toggle, open };
}
