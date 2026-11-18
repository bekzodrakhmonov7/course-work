"use client";

import { useParams, useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { useActiveHub, useActivePage, useApiClient, useHubPermissions, WikiTopbar } from "@/components/shell";
import { Icon } from "@/components/ui/icon";
import { PageContent, VersionHistory, ViewingVersionBanner, useVersionHistory } from "@/components/page-content";
import { countPagesUnder, RESTORABLE_DAYS, restorableUntil } from "@/lib/deleted-pages";
import { displayName, formatDate, timeAgo } from "@/lib/utils";
import { DeletePageButton } from "./delete-page-button";

/**
 * What the confirmation of deleting a page says: the child pages that go with it, and until when it can be
 * restored under the period of restoring in force.
 */
function deletingSays(pagesUnder: number, restorableDays: number): string {
  const going =
    pagesUnder === 0
      ? "No child pages go with it."
      : pagesUnder === 1
        ? "1 child page goes with it."
        : `${pagesUnder} child pages go with it.`;
  return `${going} It can be restored until ${formatDate(restorableUntil(restorableDays))}.`;
}

export default function PageReaderPage() {
  const { hubId, pageId } = useParams<{ hubId: string; pageId: string }>();
  const router = useRouter();
  const api = useApiClient();
  const { user, refreshUser } = useAuth();
  const { hub, pages, refreshPages } = useActiveHub();
  const { canEditPages, canDisposeOf } = useHubPermissions();
  const { page, replace } = useActivePage();

  const history = useVersionHistory({
    hubId,
    pageId,
    onRestored: (restored) => {
      replace(restored);
      void refreshPages(); // the restored title may differ
    },
  });
  const { viewing } = history;

  async function deletePage() {
    await api.pages.remove(hubId, pageId);
    await refreshPages();
    router.push(`/hubs/${hubId}`);
  }

  const shown = viewing ?? page;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Hubs", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hub.id}` },
          { label: page.title },
        ]}
        actions={
          !viewing && canEditPages ? (
            <div className="flex items-center gap-1">
              <button
                onClick={() => router.push(`/hubs/${hub.id}/pages/${page.id}/edit`)}
                className="p-2 text-[#737686] hover:bg-[#EAEDFF] rounded-full transition-all scale-95 active:opacity-80"
                title="Edit page"
              >
                <Icon name="edit" />
              </button>
              {canDisposeOf(page) && (
                <DeletePageButton
                  onConfirm={deletePage}
                  // The period of restoring in force now, which a system administrator may have changed since.
                  onOpen={refreshUser}
                  consequence={deletingSays(countPagesUnder(pages, page.id), user?.restorable_days ?? RESTORABLE_DAYS)}
                />
              )}
            </div>
          ) : undefined
        }
      />

      <PageContent html={shown.content} hubId={hubId} pageId={pageId} attachments={page.attachments}>
        <header className="mb-4">
          <h1 className="text-2xl font-bold text-[#0B1C30] mb-3">{shown.title}</h1>
          <div className="flex items-center gap-3 text-sm text-[#737686]">
            <div className="flex items-center gap-1">
              <Icon name="person" className="text-[16px]" />
              <span>
                Written by <span className="text-[#2563EB] font-medium">{displayName(page.created_by)}</span>
              </span>
            </div>
            <span className="mx-2 text-[#C3C6D7]">•</span>
            <div className="flex items-center gap-1">
              <Icon name="schedule" className="text-[16px]" />
              <span>Updated {timeAgo(page.updated_at)}</span>
            </div>
            {page.latest_version_number ? (
              <>
                <span className="mx-2 text-[#C3C6D7]">•</span>
                <VersionHistory
                  latestNumber={page.latest_version_number}
                  versions={history.versions}
                  loading={history.loading}
                  open={history.open}
                  onOpenChange={history.setOpen}
                  viewing={viewing}
                  onPick={history.view}
                />
              </>
            ) : null}
          </div>
        </header>

        {viewing && !viewing.is_latest && (
          <ViewingVersionBanner
            version={viewing}
            onRestore={canEditPages ? () => void history.restore() : undefined}
            onBack={() => history.view(null)}
            restoring={history.restoring}
            error={history.error}
          />
        )}
      </PageContent>
    </>
  );
}
