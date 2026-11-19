"use client";

import type { PagePublic } from "@/lib/api";
import { canDisposeOfPage, canEditPages, canManageHub, canSeeIndexStatus } from "@/lib/permissions";
import { useAuth } from "@/components/auth-provider";
import { useActiveHub } from "./hub-provider";

/**
 * The permission questions of the active hub, answered for the signed-in
 * user. Only call below the hub gate; the rules live in `@/lib/permissions`.
 */
export function useHubPermissions(): {
  canEditPages: boolean;
  canManageHub: boolean;
  canSeeIndexStatus: boolean;
  /** May the signed-in user move and delete this page of the hub? */
  canDisposeOf: (page: Pick<PagePublic, "created_by_id">) => boolean;
} {
  const { myRole, hub } = useActiveHub();
  const { user } = useAuth();
  return {
    canEditPages: canEditPages(myRole, hub),
    canManageHub: canManageHub(myRole),
    canSeeIndexStatus: canSeeIndexStatus(myRole),
    canDisposeOf: (page) => canDisposeOfPage(user, myRole, hub, page),
  };
}
