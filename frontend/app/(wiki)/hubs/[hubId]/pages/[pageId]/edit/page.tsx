"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useApi } from "@/components/auth-provider";
import { useActiveHub, WikiSkeleton } from "@/components/shell";
import { PageEditor } from "@/components/page-editor";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { ApiError, describeError, type PagePublic } from "@/lib/api";

export default function PageEditorPage() {
  const params = useParams<{ pageId: string }>();
  const router = useRouter();
  const api = useApi();
  const { hub, refreshPages } = useActiveHub();
  const [page, setPage] = useState<PagePublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<ApiError | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!api || !params.pageId) return;
    setLoading(true);
    setLoadError(null);
    api.pages
      .get(hub.id, params.pageId)
      .then(setPage)
      .catch((err) =>
        setLoadError(
          err instanceof ApiError ? err : new ApiError(describeError(err, "Failed to load page"), 0, "unknown")
        )
      )
      .finally(() => setLoading(false));
  }, [api, hub.id, params.pageId]);

  async function handleSave(title: string, content: string) {
    if (!api || !params.pageId) return;
    setSaving(true);
    try {
      await api.pages.update(hub.id, params.pageId, { title, content });
      await refreshPages();
      router.push(`/hubs/${hub.id}/pages/${params.pageId}`);
    } catch (err) {
      console.error("Failed to save page:", err);
      throw err;
    } finally {
      setSaving(false);
    }
  }

  function handleCancel() {
    if (page) {
      router.push(`/hubs/${hub.id}/pages/${page.id}`);
    } else {
      router.push(`/hubs/${hub.id}`);
    }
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

  return (
    <PageEditor
      initialTitle={page.title}
      initialContent={page.content || "<p></p>"}
      initialAttachments={page.attachments ?? []}
      hubName={hub.name}
      hubId={hub.id}
      pageId={page.id}
      onSave={handleSave}
      onCancel={handleCancel}
      saveLabel="Save"
      loading={saving}
      backButton={
        <button
          onClick={handleCancel}
          className="rounded-lg p-1.5 text-[#737686] hover:bg-[#F1F4FF] transition-colors"
          title="Back to page"
        >
          <Icon name="arrow_back" />
        </button>
      }
    />
  );
}
