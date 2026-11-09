"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useApi } from "@/components/auth-provider";
import { useActiveHub, useHubPermissions, WikiTopbar, WikiSkeleton } from "@/components/shell";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { PageContent, VersionHistory, ViewingVersionBanner, useVersionHistory } from "@/components/page-content";
import { displayName, timeAgo } from "@/lib/utils";
import { ApiError, describeError, type PagePublic } from "@/lib/api";
import { DeletePageButton } from "./delete-page-button";

export default function PageReaderPage() {
  const { hubId, pageId } = useParams<{ hubId: string; pageId: string }>();
  const router = useRouter();
  const api = useApi();
  const { hub, refreshPages } = useActiveHub();
  const { canEditPages } = useHubPermissions();
  const [page, setPage] = useState<PagePublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<ApiError | null>(null);

  const history = useVersionHistory({
    hubId,
    pageId,
    onRestored: (restored) => {
      setPage(restored);
      void refreshPages(); // the restored title may differ
    },
  });
  const { viewing } = history;

  useEffect(() => {
    if (!api || !hubId || !pageId) return;
    setLoading(true);
    setLoadError(null);
    api.pages
      .get(hubId, pageId)
      .then(setPage)
      .catch((err) =>
        setLoadError(err instanceof ApiError ? err : new ApiError(describeError(err, "Failed to load page"), 0, "unknown"))
      )
      .finally(() => setLoading(false));
  }, [api, hubId, pageId]);

  async function deletePage() {
    if (!api) return;
    await api.pages.remove(hubId, pageId);
    await refreshPages();
    router.push(`/hubs/${hubId}`);
  }

  if (loading) return <WikiSkeleton />;

  if (loadError) {
    return (
      <main className="flex-1 p-6">
        <ErrorBanner message={loadError.message} />
        {loadError.kind === "not_found" && (
          <Link href={`/hubs/${hub.id}`} className="mt-4 inline-block text-sm font-medium text-[#2563EB] hover:underline">
            Back to hub
          </Link>
        )}
      </main>
    );
  }

  if (!page) return null;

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
              <DeletePageButton onConfirm={deletePage} />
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
            onRestore={() => void history.restore()}
            onBack={() => history.view(null)}
            restoring={history.restoring}
            error={history.error}
          />
        )}
      </PageContent>
    </>
  );
}
