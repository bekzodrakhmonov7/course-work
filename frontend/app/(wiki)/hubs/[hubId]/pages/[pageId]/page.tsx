"use client";

import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useActiveHub, useApiClient, useHubPermissions, WikiTopbar, WikiSkeleton } from "@/components/shell";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useResource } from "@/components/ui/use-resource";
import { PageContent, VersionHistory, ViewingVersionBanner, useVersionHistory } from "@/components/page-content";
import { displayName, timeAgo } from "@/lib/utils";
import { DeletePageButton } from "./delete-page-button";

export default function PageReaderPage() {
  const { hubId, pageId } = useParams<{ hubId: string; pageId: string }>();
  const router = useRouter();
  const api = useApiClient();
  const { hub, refreshPages } = useActiveHub();
  const { canEditPages } = useHubPermissions();
  const pageRes = useResource((client) => client.pages.get(hubId, pageId), [hubId, pageId], {
    fallback: "Failed to load page",
  });

  const history = useVersionHistory({
    hubId,
    pageId,
    onRestored: (restored) => {
      pageRes.setData(() => restored);
      void refreshPages(); // the restored title may differ
    },
  });
  const { viewing } = history;

  async function deletePage() {
    await api.pages.remove(hubId, pageId);
    await refreshPages();
    router.push(`/hubs/${hubId}`);
  }

  if (pageRes.status === "loading") return <WikiSkeleton />;

  if (pageRes.status === "error") {
    return (
      <main className="flex-1 p-6">
        <ErrorBanner message={pageRes.error.message} />
        {pageRes.error.kind === "not_found" && (
          <Link href={`/hubs/${hub.id}`} className="mt-4 inline-block text-sm font-medium text-[#2563EB] hover:underline">
            Back to hub
          </Link>
        )}
      </main>
    );
  }

  const page = pageRes.data;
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
