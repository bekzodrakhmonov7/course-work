"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useActiveHub, useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Spinner } from "@/components/ui/spinner";
import { useResource } from "@/components/ui/use-resource";
import type { DeletedPagePublic } from "@/lib/api";
import { daysLeft } from "@/lib/deleted-pages";
import { canRestoreDeletedPages, canSeeDeletedPages } from "@/lib/permissions";
import { displayName, formatDate } from "@/lib/utils";
import { daysLeftSays, pagesUnder, RestoreDeletedPageModal } from "./restore-deleted-page";

/**
 * The hub's deleted pages that can still be restored, each with its facts and, where it may be, a Restore button.
 * Each entry opens the deleted page to be read before restoring it.
 */
export default function DeletedPagesPage() {
  const { hubId } = useParams<{ hubId: string }>();
  const { hub, myRole } = useActiveHub();
  const allowed = useRequireAccess(canSeeDeletedPages(myRole), `/hubs/${hubId}`);
  const mayRestore = canRestoreDeletedPages(myRole, hub);
  const deleted = useResource((client) => client.deletedPages.list(hubId), [hubId], {
    fallback: "Failed to load deleted pages",
    enabled: allowed,
  });
  const [restoring, setRestoring] = useState<DeletedPagePublic | null>(null);

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hubId}` },
          { label: "Deleted pages" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-5xl space-y-4">
          <div>
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Deleted pages</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              {mayRestore
                ? "A deleted page comes back with the pages that went with it."
                : "Pages are not restored while the hub is archived."}
            </p>
          </div>
          {deleted.status === "error" ? (
            <ErrorBanner message={deleted.error.message} />
          ) : deleted.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : deleted.data.length === 0 ? (
            <p className="text-[13px] text-[#737686]">No deleted pages.</p>
          ) : (
            <ul className="divide-y divide-[#C3C6D7] rounded-lg border border-[#C3C6D7] bg-white">
              {deleted.data.map((entry) => (
                <li key={entry.id} aria-label={entry.title} className="flex items-center gap-4 px-5 py-3">
                  <div className="min-w-0 flex-1">
                    <Link
                      href={`/hubs/${hubId}/deleted-pages/${entry.id}`}
                      className="block truncate text-sm font-medium text-[#0B1C30] hover:text-[#2563EB] hover:underline"
                    >
                      {entry.title}
                    </Link>
                    <p className="text-[12px] text-[#737686]">
                      Deleted {entry.deleted_with !== null && `with “${entry.deleted_with}” `}by{" "}
                      {displayName(entry.deleted_by)} on {formatDate(entry.deleted_at)} ·{" "}
                      {pagesUnder(entry.pages_under)} · {daysLeftSays(daysLeft(entry.restorable_until))}, until{" "}
                      {formatDate(entry.restorable_until)}
                    </p>
                  </div>
                  {mayRestore && (
                    <Button variant="secondary" size="sm" onClick={() => setRestoring(entry)}>
                      Restore
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </main>

      {restoring && <RestoreDeletedPageModal deleted={restoring} onClose={() => setRestoring(null)} />}
    </>
  );
}
