"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useApi } from "@/components/auth-provider";
import { PageEditor } from "@/components/page-editor";
import { WikiLayout, WikiSkeleton } from "@/components/wiki-layout";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { ApiError, describeError, type HubPublic } from "@/lib/api";

export default function NewPagePage() {
  const params = useParams<{ hubId: string }>();
  const router = useRouter();
  const api = useApi();
  const [hub, setHub] = useState<HubPublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<ApiError | null>(null);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!api || !params.hubId) return;
    setLoadError(null);
    api.hubs
      .get(params.hubId)
      .then(setHub)
      .catch((err) =>
        setLoadError(
          err instanceof ApiError ? err : new ApiError(describeError(err, "Failed to load hub"), 0, "unknown")
        )
      )
      .finally(() => setLoading(false));
  }, [api, params.hubId]);

  async function handleCreate(title: string, content: string) {
    if (!api || !params.hubId || !title.trim()) return;
    setCreating(true);
    try {
      const page = await api.pages.create(params.hubId, { title: title.trim(), content });
      router.push(`/hubs/${params.hubId}/pages/${page.id}`);
    } catch (err) {
      console.error("Failed to create page:", err);
      throw err;
    } finally {
      setCreating(false);
    }
  }

  function handleCancel() {
    if (hub) {
      router.push(`/hubs/${hub.id}`);
    } else {
      router.push("/dashboard");
    }
  }

  if (loading) {
    return (
      <WikiLayout hubId={params.hubId}>
        <WikiSkeleton />
      </WikiLayout>
    );
  }

  if (loadError) {
    return (
      <WikiLayout hubId={params.hubId}>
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

  if (!hub) return null;

  return (
    <WikiLayout hubId={params.hubId}>
      <PageEditor
        hubName={hub.name}
        hubId={hub.id}
        onSave={handleCreate}
        onCancel={handleCancel}
        saveLabel="Create"
        loading={creating}
        backButton={
          <button
            onClick={handleCancel}
            className="rounded-lg p-1.5 text-[#737686] hover:bg-[#F1F4FF] transition-colors"
            title="Back to hub"
          >
            <Icon name="arrow_back" />
          </button>
        }
      />
    </WikiLayout>
  );
}
