"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useActiveHub, useRequireAccess, WikiTopbar } from "@/components/shell";
import { PageContent } from "@/components/page-content";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Spinner } from "@/components/ui/spinner";
import { useResource } from "@/components/ui/use-resource";
import type { DeletedPageInTree, DeletedPageRead } from "@/lib/api";
import { daysLeft, daysLeftSays, NOT_RESTORED_WHILE_ARCHIVED } from "@/lib/deleted-pages";
import { canRestoreDeletedPages, canSeeDeletedPages } from "@/lib/permissions";
import { displayName, formatDate } from "@/lib/utils";
import { RestoreDeletedPageModal } from "../restore-deleted-page";

/**
 * A deleted page read before restoring it, as it was when it was deleted: the bar saying it is deleted, with the
 * Restore button; its text with its images; its attachments by name; and beside it the tree of the pages under it
 * that would come back, each opening the same way. No version history.
 */
export default function DeletedPageReader() {
  const { hubId, pageId } = useParams<{ hubId: string; pageId: string }>();
  const { hub, myRole } = useActiveHub();
  const allowed = useRequireAccess(canSeeDeletedPages(myRole), `/hubs/${hubId}`);
  const deleted = useResource((client) => client.deletedPages.get(hubId, pageId), [hubId, pageId], {
    fallback: "Failed to load the deleted page",
    enabled: allowed,
  });
  const [restoring, setRestoring] = useState(false);

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hubId}` },
          { label: "Deleted pages", href: `/hubs/${hubId}/deleted-pages` },
          ...(deleted.status === "ready" ? [{ label: deleted.data.title }] : []),
        ]}
      />
      {deleted.status === "error" ? (
        <main className="flex-1 p-6">
          <ErrorBanner message={deleted.error.message} />
        </main>
      ) : deleted.status === "loading" ? (
        <div className="flex flex-1 items-center justify-center">
          <Spinner className="h-8 w-8" />
        </div>
      ) : (
        <>
          <DeletedBar
            deleted={deleted.data}
            onRestore={canRestoreDeletedPages(myRole, hub) ? () => setRestoring(true) : undefined}
          />
          <div className="flex flex-1 overflow-hidden">
            <PageContent
              html={deleted.data.content}
              hubId={hubId}
              pageId={pageId}
              // A document of a deleted page is refused to everyone: a link to one in the text shows as unavailable.
              attachments={deleted.data.attachments.filter((attachment) => attachment.is_image)}
            >
              <header className="mb-4">
                <h1 className="text-2xl font-bold text-[#0B1C30] mb-3">{deleted.data.title}</h1>
                {deleted.data.attachments.length > 0 && (
                  <ul aria-label="Attachments" className="flex flex-wrap gap-2 text-[13px] text-[#434655]">
                    {deleted.data.attachments.map((attachment) => (
                      <li
                        key={attachment.id}
                        className="inline-flex items-center rounded-md border border-[#C3C6D7] bg-[#F8F9FE] px-2 py-0.5"
                      >
                        {attachment.filename}
                      </li>
                    ))}
                  </ul>
                )}
              </header>
            </PageContent>
            {deleted.data.child_pages.length > 0 && (
              <aside className="w-56 shrink-0 overflow-y-auto border-l border-[#C3C6D7] p-3">
                <nav aria-label="Pages under it">
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#737686]">
                    Pages under it
                  </h3>
                  <PagesComingBack hubId={hubId} pages={deleted.data.child_pages} />
                </nav>
              </aside>
            )}
          </div>
          {restoring && <RestoreDeletedPageModal deleted={deleted.data} onClose={() => setRestoring(false)} />}
        </>
      )}
    </>
  );
}

/** The bar on top: the page is deleted, by whom, when and how many days are left; Restore, or why not. */
function DeletedBar({ deleted, onRestore }: { deleted: DeletedPageRead; onRestore?: () => void }) {
  return (
    <div
      role="note"
      aria-label="Deleted page"
      className="flex shrink-0 items-center gap-4 border-b border-[#C3C6D7] bg-[#DBE1FF] px-4 py-2 text-[13px] text-[#434655]"
    >
      <p className="min-w-0 flex-1">
        This page was deleted {deleted.deleted_with !== null && `with “${deleted.deleted_with}” `}by{" "}
        {displayName(deleted.deleted_by)} on {formatDate(deleted.deleted_at)} ·{" "}
        {daysLeftSays(daysLeft(deleted.restorable_until))}, until {formatDate(deleted.restorable_until)}.
        {!onRestore && ` ${NOT_RESTORED_WHILE_ARCHIVED}`}
      </p>
      {onRestore && (
        <Button size="sm" onClick={onRestore}>
          Restore
        </Button>
      )}
    </div>
  );
}

/** The pages that would come back, each opening the same way; one the reader may not restore is named, not linked. */
function PagesComingBack({ hubId, pages }: { hubId: string; pages: DeletedPageInTree[] }) {
  return (
    <ul className="space-y-1 text-[13px]">
      {pages.map((page) => (
        <li key={page.id}>
          {page.may_restore ? (
            <Link href={`/hubs/${hubId}/deleted-pages/${page.id}`} className="text-[#2563EB] hover:underline">
              {page.title}
            </Link>
          ) : (
            <span className="text-[#737686]">{page.title}</span>
          )}
          {page.child_pages.length > 0 && (
            <div className="ml-3 mt-1">
              <PagesComingBack hubId={hubId} pages={page.child_pages} />
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
