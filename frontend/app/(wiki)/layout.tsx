"use client";

import { Suspense, useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { WikiProviders, WikiSidebar, WikiSkeleton } from "@/components/shell";

/**
 * Shell for every signed-in route: the session gate, shell-level state and
 * the persistent sidebar. Pages below render only their topbar and main content.
 */
export default function WikiShellLayout({ children }: { children: ReactNode }) {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.push("/login");
  }, [user, isLoading, router]);

  if (isLoading) return <WikiSkeleton />;
  if (!user) return null;

  return (
    <WikiProviders>
      <div className="flex h-dvh overflow-hidden bg-[#F8F9FF]">
        {/* useSearchParams inside the sidebar needs a Suspense boundary. */}
        <Suspense fallback={null}>
          <WikiSidebar />
        </Suspense>
        <div className="flex flex-1 flex-col overflow-hidden">{children}</div>
      </div>
    </WikiProviders>
  );
}
