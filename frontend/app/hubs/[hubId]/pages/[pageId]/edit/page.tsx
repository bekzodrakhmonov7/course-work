"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useApi } from "@/components/auth-provider";
import { PageEditor } from "@/components/page-editor";
import { WikiLayout, WikiSkeleton } from "@/components/wiki-layout";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import {
  ApiError,
  describeError,
  type HubPublic,
  type PagePublic,
} from "@/lib/api";

export default function PageEditorPage() {
  const params = useParams<{ hubId: string; pageId: string }>();
  const router = useRouter();
  const api = useApi();
  const [hub, setHub] = useState<HubPublic | null>(null);
  const [page, setPage] = useState<PagePublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<ApiError | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!api || !params.hubId || !params.pageId) return;
    setLoading(true);
    setLoadError(null);
    Promise.all([api.hubs.get(params.hubId), api.pages.get(params.hubId, params.pageId)])
      .then(([h, p]) => {
        setHub(h);
        setPage(p);
      })
      .catch((err) =>
        setLoadError(
          err instanceof ApiError ? err : new ApiError(describeError(err, "Failed to load page"), 0, "unknown")
        )
      )
      .finally(() => setLoading(false));
  }, [api, params.hubId, params.pageId]);

  async function handleSave(title: string, content: string) {
    if (!api || !params.hubId || !params.pageId) return;
    setSaving(true);
    try {
      await api.pages.update(params.hubId, params.pageId, { title, content });
      router.push(`/hubs/${params.hubId}/pages/${params.pageId}`);
    } catch (err) {
      console.error("Failed to save page:", err);
      throw err;
    } finally {
      setSaving(false);
    }
  }

  function handleCancel() {
    if (hub && page) {
      router.push(`/hubs/${hub.id}/pages/${page.id}`);
    } else {
      router.push("/dashboard");
    }
  }

  if (loading) {
    return (
      <WikiLayout hubId={params.hubId} currentPageId={params.pageId}>
        <WikiSkeleton />
      </WikiLayout>
    );
  }

  if (loadError) {
    return (
      <WikiLayout hubId={params.hubId} currentPageId={params.pageId}>
        <main className="flex-1 p-6">
          <ErrorBanner message={loadError.message} />
          {loadError.kind === "not_found" && (
            <Link href="/dashboard" className="mt-4 inline-block text-sm font-medium text-[#2563EB] hover:underline">
              Back to dashboard
            </Link>
          )}
        </main>
      </WikiLayout>
    );
  }

  if (!hub || !page) return null;

  return (
    <WikiLayout hubId={params.hubId} currentPageId={params.pageId}>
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
    </WikiLayout>
  );
}
