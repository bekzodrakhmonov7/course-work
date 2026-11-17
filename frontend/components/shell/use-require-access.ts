"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

/**
 * The one place a page turns a permission answer into a redirect.
 *
 * `allowed` must be a settled answer, not a loading state: call this below
 * the gates that decide it (the session gate for `canSeeAdminArea(user)`, the
 * hub gate for `useHubPermissions()`). When it is false the route is replaced
 * by `redirectTo` from an effect, never during render, so React 19 does not
 * warn and StrictMode does not navigate twice. Returns `allowed`; the caller
 * renders `null` until it is true.
 */
export function useRequireAccess(allowed: boolean, redirectTo: string): boolean {
  const router = useRouter();

  useEffect(() => {
    if (!allowed) router.replace(redirectTo);
  }, [allowed, redirectTo, router]);

  return allowed;
}
