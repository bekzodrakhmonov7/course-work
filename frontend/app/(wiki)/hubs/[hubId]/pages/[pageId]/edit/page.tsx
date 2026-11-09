"use client";

import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useActiveHub, useApiClient, WikiSkeleton } from "@/components/shell";
import { PageEditor } from "@/components/page-editor";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useResource } from "@/components/ui/use-resource";

export default function PageEditorPage() {
  const params = useParams<{ pageId: string }>();
  const router = useRouter();
  const api = useApiClient();
  const { hub, refreshPages } = useActiveHub();
  const pageRes = useResource((client) => client.pages.get(hub.id, params.pageId), [hub.id, params.pageId], {
    fallback: "Failed to load page",
    enabled: Boolean(params.pageId),
  });

  /** Rejections surface in the editor's banner. */
  async function handleSave(title: string, content: string) {
    await api.pages.update(hub.id, params.pageId, { title, content });
    await refreshPages();
    router.push(`/hubs/${hub.id}/pages/${params.pageId}`);
  }

  function handleCancel() {
    if (pageRes.data) {
      router.push(`/hubs/${hub.id}/pages/${pageRes.data.id}`);
    } else {
      router.push(`/hubs/${hub.id}`);
    }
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

  return (
    <PageEditor
      mode="edit"
      initialPage={page}
      hubName={hub.name}
      hubId={hub.id}
      pageId={page.id}
      onSave={handleSave}
      onCancel={handleCancel}
    />
  );
}
