"use client";

import { canEditPages, canManageHub } from "@/lib/permissions";
import { useActiveHub } from "./hub-provider";

/**
 * The permission questions of the active hub, answered for the signed-in
 * user. Only call below the hub gate; the rules live in `@/lib/permissions`.
 */
export function useHubPermissions(): { canEditPages: boolean; canManageHub: boolean } {
  const { myRole } = useActiveHub();
  return { canEditPages: canEditPages(myRole), canManageHub: canManageHub(myRole) };
}
