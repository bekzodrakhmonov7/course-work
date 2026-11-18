"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { useHub, WikiTopbar } from "@/components/shell";
import { Spinner } from "@/components/ui/spinner";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { isArchived } from "@/lib/permissions";
import { formatDate } from "@/lib/utils";

/**
 * Hub gate: renders children only once the active hub is loaded, so every
 * page below may call useActiveHub() without null checks. Loading and error
 * states stay inside the content column; the sidebar remains visible.
 */
export default function HubLayout({ children }: { children: ReactNode }) {
  const hub = useHub();

  if (hub.status === "ready") {
    // Every screen of an archived hub says so, and since when; who archived it is for the hub directory.
    const activeHub = hub.hub;
    return (
      <>
        {isArchived(activeHub) && (
          <p
            role="note"
            className="flex shrink-0 items-center gap-2 border-b border-[#C3C6D7] bg-[#DBE1FF] px-4 py-2 text-[13px] font-medium text-[#434655]"
          >
            This hub was archived on {formatDate(activeHub.archived_at)} and is read-only.
          </p>
        )}
        {children}
      </>
    );
  }

  if (hub.status === "error") {
    // An id that is not even well-formed (422) names no hub: same as not found.
    const malformed = hub.error.kind === "validation";
    const retryable = hub.error.kind !== "not_found" && hub.error.kind !== "forbidden" && !malformed;
    return (
      <>
        <WikiTopbar breadcrumbs={[{ label: "Home", href: "/dashboard" }]} />
        <main className="flex-1 p-6">
          <ErrorBanner
            message={malformed ? "Hub not found" : hub.error.message}
            action={
              retryable ? (
                <Button size="sm" variant="secondary" onClick={hub.retry}>
                  Retry
                </Button>
              ) : undefined
            }
          />
          {!retryable && (
            <Link href="/dashboard" className="mt-4 inline-block text-sm font-medium text-[#2563EB] hover:underline">
              Back to dashboard
            </Link>
          )}
        </main>
      </>
    );
  }

  return (
    <div className="flex flex-1 items-center justify-center">
      <Spinner className="h-8 w-8" />
    </div>
  );
}
