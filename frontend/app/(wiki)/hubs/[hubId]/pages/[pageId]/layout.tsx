"use client";

import type { ReactNode } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { PageProvider, useActiveHub, usePage, WikiSkeleton } from "@/components/shell";
import { ErrorBanner } from "@/components/ui/error-banner";

/**
 * Page gate: loads the page named by the `[pageId]` segment once, so the
 * reader and the editor below may call useActivePage() without null checks
 * and share one load. Sits under the hub gate, so the hub is always ready.
 */
export default function PageLayout({ children }: { children: ReactNode }) {
  const { pageId } = useParams<{ pageId: string }>();
  const { hub } = useActiveHub();
  return (
    <PageProvider hubId={hub.id} pageId={pageId}>
      <PageGate hubId={hub.id}>{children}</PageGate>
    </PageProvider>
  );
}

function PageGate({ hubId, children }: { hubId: string; children: ReactNode }) {
  const page = usePage();

  if (page.status === "ready") return <>{children}</>;

  if (page.status === "error") {
    // An id that is not even well-formed (422) names no page: same as not found.
    const malformed = page.error.kind === "validation";
    return (
      <main className="flex-1 p-6">
        <ErrorBanner message={malformed ? "Page not found" : page.error.message} />
        {(page.error.kind === "not_found" || malformed) && (
          <Link href={`/hubs/${hubId}`} className="mt-4 inline-block text-sm font-medium text-[#2563EB] hover:underline">
            Back to hub
          </Link>
        )}
      </main>
    );
  }

  return <WikiSkeleton />;
}
