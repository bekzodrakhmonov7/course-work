"use client";

import { useEffect, useRef } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { Icon } from "@/components/ui/icon";
import { useResource } from "@/components/ui/use-resource";
import { canSeeAdminArea } from "@/lib/permissions";

/**
 * The notice every system administrator sees above every screen while a version has been delayed for longer than
 * the installation's threshold, leading to the indexing overview; nothing to anyone else. Read again at each
 * change of address, so that it goes once nothing is delayed.
 */
export function IndexingDelayNotice() {
  const { user } = useAuth();
  const pathname = usePathname();
  const allowed = canSeeAdminArea(user);
  const overviewRes = useResource((api) => api.indexing.overview(), [], {
    fallback: "Failed to load the indexing overview",
    enabled: allowed,
  });
  // Read again at each later address, keeping the notice as it is meanwhile.
  const { reload } = overviewRes;
  const lastPath = useRef(pathname);
  useEffect(() => {
    if (pathname === lastPath.current) return;
    lastPath.current = pathname;
    if (allowed) void reload();
  }, [allowed, pathname, reload]);

  if (!allowed || overviewRes.status !== "ready" || !overviewRes.data.delayed_too_long) return null;
  return (
    <Link
      href="/admin/indexing"
      className="flex items-center gap-2 border-b border-[#C3C6D7] bg-[#FFDAD6] px-6 py-2 text-[13px] text-[#BA1A1A] hover:underline"
    >
      <Icon name="warning" className="text-[16px]" />
      <span>{`Indexing has been delayed for longer than ${overviewRes.data.delay_notice_minutes} minutes.`}</span>
      <span className="font-semibold">See the indexing overview</span>
    </Link>
  );
}
