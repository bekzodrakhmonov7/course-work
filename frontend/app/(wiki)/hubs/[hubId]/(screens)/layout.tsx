"use client";

import type { ReactNode } from "react";
import { useSelectedLayoutSegment } from "next/navigation";
import { useActiveHub, useRequireAccess } from "@/components/shell";
import { hubScreen } from "@/lib/screens";

/**
 * Gate of the hub's screens, below the hub gate: a screen of `HUB_SCREENS` renders only for the members its
 * `canSee` lets in. Anyone else is sent back to the hub and the screen never renders, so it loads nothing it would
 * only be refused. A folder here that is not in the table lets nobody in.
 */
export default function HubScreensLayout({ children }: { children: ReactNode }) {
  const segment = useSelectedLayoutSegment();
  const { hub, myRole } = useActiveHub();
  const screen = hubScreen(segment);
  const allowed = useRequireAccess(!!screen && screen.canSee(myRole), `/hubs/${hub.id}`);
  return allowed ? <>{children}</> : null;
}
