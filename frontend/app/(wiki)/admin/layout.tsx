"use client";

import type { ReactNode } from "react";
import { useAuth } from "@/components/auth-provider";
import { useRequireAccess } from "@/components/shell";
import { canSeeAdminArea } from "@/lib/permissions";

/**
 * Administration gate: every screen below is for system administrators only. Anyone else is sent to the
 * dashboard and no screen renders, so none loads what it would only be refused.
 */
export default function AdminLayout({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  return allowed ? <>{children}</> : null;
}
