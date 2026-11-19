"use client";

import { Suspense, useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { AuthenticatorSetUpDue } from "@/components/authenticator-set-up-due";
import { IndexingDelayNotice, WikiProviders, WikiSidebar, WikiSkeleton } from "@/components/shell";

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
  // A set-up session opens nothing of the wiki: set-up is shown at every address, and nothing else.
  if (user.set_up_due) return <AuthenticatorSetUpDue />;

  return (
    <WikiProviders>
      <div className="flex h-dvh overflow-hidden bg-[#F8F9FF]">
        {/* useSearchParams inside the sidebar needs a Suspense boundary. */}
        <Suspense fallback={null}>
          <WikiSidebar />
        </Suspense>
        <div className="flex flex-1 flex-col overflow-hidden">
          <IndexingDelayNotice />
          {children}
        </div>
      </div>
    </WikiProviders>
  );
}
