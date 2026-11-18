"use client";

import { canEditPages, canManageHub, canSeeIndexStatus } from "@/lib/permissions";
import { useActiveHub } from "./hub-provider";

/**
 * The permission questions of the active hub, answered for the signed-in
 * user. Only call below the hub gate; the rules live in `@/lib/permissions`.
 */
export function useHubPermissions(): { canEditPages: boolean; canManageHub: boolean; canSeeIndexStatus: boolean } {
  const { myRole, hub } = useActiveHub();
  return {
    canEditPages: canEditPages(myRole, hub),
    canManageHub: canManageHub(myRole),
    canSeeIndexStatus: canSeeIndexStatus(myRole),
  };
}
