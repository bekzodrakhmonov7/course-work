"use client";

import { useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { useActiveHub, useActivePage, useApiClient, useHubPermissions, WikiTopbar } from "@/components/shell";
import { AttachmentList, DeleteAttachment, attachmentsReferencedIn } from "@/components/attachments";
import { IndexStatusNote, IndexStatusPill } from "@/components/index-status";
import { Icon } from "@/components/ui/icon";
import { PageContent, VersionHistory, ViewingVersionBanner, useVersionHistory } from "@/components/page-content";
import { PagePath, PagePicker } from "@/components/page-tree";
import { deletingSays, RESTORABLE_DAYS } from "@/lib/deleted-pages";
import { pageAndPagesUnder } from "@/lib/page-tree";
import type { PagePublic } from "@/lib/api";
import { displayName, timeAgo } from "@/lib/utils";
import { DeletePageButton } from "./delete-page-button";

export default function PageReaderPage() {
  const { hubId, pageId } = useParams<{ hubId: string; pageId: string }>();
  const router = useRouter();
  const api = useApiClient();
  const { user, refreshUser } = useAuth();
  const { hub, pages, refreshPages } = useActiveHub();
  const { canEditPages, canSeeIndexStatus, canDisposeOf } = useHubPermissions();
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

  const [moving, setMoving] = useState(false);
  // The page cannot go under itself or a page under it; those pages move with it, and go with it when it is deleted.
  const movesWithIt = useMemo(() => pageAndPagesUnder(pages, page.id), [pages, page.id]);
  const pagesUnder = movesWithIt.size - 1;
  // Where the page stands as the hub's pages say, the list the path and the tree are drawn from.
  const place = pages.find((p) => p.id === page.id)?.parent_id ?? null;

  /** A refusal is shown in the picker, and the pages are loaded again either way. */
  async function movePage(parentId: string | null) {
    if (parentId === place) return; // the current place: nothing to send
    try {
      replace(await api.pages.update(hubId, pageId, { parent_id: parentId }));
    } finally {
      await refreshPages();
    }
  }

  /** Indexes the newest version again, after its indexing failed: the version the page's index status is of. */
  async function tryTheNewestAgain() {
    replace({ ...page, index_status: await api.pages.tryAgain(hubId, pageId, page.index_status!.version_id) });
  }

  async function deletePage() {
    await api.pages.remove(hubId, pageId);
    await refreshPages();
    router.push(`/hubs/${hubId}`);
  }

  const shown = viewing ?? page;
  // The attachments the page shows: an attachment reference resolves only on the page that owns the attachment.
  const shownAttachments = useMemo(() => attachmentsReferencedIn(page.content), [page.content]);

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
              <button
                onClick={() => router.push(`/hubs/${hub.id}/pages/new?parent=${page.id}`)}
                className="p-2 text-[#737686] hover:bg-[#EAEDFF] rounded-full transition-all scale-95 active:opacity-80"
                title="Add child page"
              >
                <Icon name="add" />
              </button>
              {canDisposeOf(page) && (
                <>
                  <button
                    onClick={() => setMoving(true)}
                    className="p-2 text-[#737686] hover:bg-[#EAEDFF] rounded-full transition-all scale-95 active:opacity-80"
                    title="Move page"
                  >
                    <Icon name="drive_file_move" />
                  </button>
                  <DeletePageButton
                    onConfirm={deletePage}
                    // The period of restoring in force now, which a system administrator may have changed since.
                    onOpen={refreshUser}
                    consequence={deletingSays(pagesUnder, user?.restorable_days ?? RESTORABLE_DAYS)}
                  />
                </>
              )}
            </div>
          ) : undefined
        }
      />

      <PageContent
        html={shown.content}
        hubId={hubId}
        pageId={pageId}
        attachments={page.attachments}
        belowBody={
          <AttachmentList
            hubId={hubId}
            pageId={pageId}
            mark={
              canSeeIndexStatus
                ? (attachment, replaceInTheList) => (
                    <>
                      <IndexStatusPill status={attachment.index_status} />
                      <IndexStatusNote
                        status={attachment.index_status}
                        onTryAgain={
                          canEditPages
                            ? async () =>
                                replaceInTheList({
                                  ...attachment,
                                  // The version the attachment's index status is of, its newest.
                                  index_status: await api.attachments.tryAgain(
                                    hubId,
                                    pageId,
                                    attachment.id,
                                    attachment.index_status!.version_id
                                  ),
                                })
                            : undefined
                        }
                      />
                    </>
                  )
                : undefined
            }
            action={
              canEditPages
                ? (attachment, leaveTheList) => (
                    <DeleteAttachment
                      hubId={hubId}
                      pageId={pageId}
                      attachment={attachment}
                      shownByThePage={shownAttachments.has(attachment.id)}
                      onDeleted={() => {
                        leaveTheList();
                        // The page's own attachments drive its attachment references: one of it is now unavailable.
                        replace({ ...page, attachments: page.attachments.filter((a) => a.id !== attachment.id) });
                      }}
                    />
                  )
                : undefined
            }
          />
        }
      >
        <header className="mb-4">
          <PagePath hubId={hub.id} pages={pages} pageId={page.id} />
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
          {canSeeIndexStatus && <RejectedVersion page={page} />}
          {canSeeIndexStatus && <AnswersComeFrom page={page} />}
          {canSeeIndexStatus && (
            <NewestVersionStatus page={page} onTryAgain={canEditPages ? tryTheNewestAgain : undefined} />
          )}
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

      {moving && (
        <PagePicker
          title={`Move ${page.title}`}
          pages={pages}
          current={place}
          disabled={movesWithIt}
          note={
            pagesUnder > 0 && (
              <p className="mb-3 text-[13px] text-[#737686]">
                {pagesUnder === 1 ? "1 page under it moves with it." : `${pagesUnder} pages under it move with it.`}
              </p>
            )
          }
          onPick={movePage}
          onClose={() => setMoving(false)}
          submitLabel="Move"
          pendingLabel="Moving..."
        />
      )}
    </>
  );
}

/**
 * For editors and hub administrators, while the newest version is not current, or is current with its passages waiting
 * for the hub's embedding model: its index status, with the delayed mark or the reason of a failure and "Try again".
 */
function NewestVersionStatus({ page, onTryAgain }: { page: PagePublic; onTryAgain?: () => Promise<void> }) {
  if (!page.index_status) return null;
  if (page.current_version_number === page.latest_version_number && !page.index_status.waiting_for_embedding_model) {
    return null;
  }
  return (
    <div
      role="status"
      aria-label="Index status of the newest version"
      className="mt-2 flex flex-wrap items-center gap-1.5 text-[13px] text-[#434655]"
    >
      <IndexStatusPill status={page.index_status} />
      <IndexStatusNote status={page.index_status} onTryAgain={onTryAgain} />
    </div>
  );
}

/**
 * For editors and hub administrators, while the newest version is not current: the version answers come from
 * (docs/adr/0005). DESIGN.md: Body XS, On Surface Variant, with an info icon in Secondary.
 */
function AnswersComeFrom({ page }: { page: PagePublic }) {
  const current = page.current_version_number;
  if (current === undefined || current === page.latest_version_number) return null;
  return (
    <p className="mt-2 flex items-center gap-1.5 text-[13px] text-[#434655]">
      <Icon name="info" className="text-[16px] text-[#565E74] shrink-0" />
      {current === null
        ? "The assistant does not answer from this page yet."
        : `The assistant still answers from version ${current}.`}
    </p>
  );
}

/**
 * For editors and hub administrators, while the page's last version was rejected: that the next edit starts from the
 * newest version not rejected, and the note of the hub administrator who rejected it. DESIGN.md: Body XS, On Surface
 * Variant, with an info icon in Error; the note in a quote.
 */
function RejectedVersion({ page }: { page: PagePublic }) {
  const rejection = page.rejection;
  if (!rejection) return null;
  const from = page.latest_version_number ? `version ${page.latest_version_number}` : "an empty page";
  return (
    <div role="status" aria-label="Rejected version" className="mt-2 text-[13px] text-[#434655]">
      <p className="flex items-center gap-1.5">
        <Icon name="block" className="text-[16px] text-[#BA1A1A] shrink-0" />
        <span>
          Version {rejection.version_number} was rejected by a hub administrator. Your next edit starts from {from}.
        </span>
      </p>
      {rejection.note && (
        <blockquote className="mt-1 border-l-2 border-[#C3C6D7] pl-2">{rejection.note}</blockquote>
      )}
    </div>
  );
}
