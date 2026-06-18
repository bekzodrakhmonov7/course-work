"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { PageEditor } from "@/components/page-editor";
import { WikiLayout, WikiSkeleton } from "@/components/wiki-layout";
import { Icon } from "@/components/ui/icon";
import { fetchHub, createPage, type HubPublic } from "@/lib/api";

export default function NewPagePage() {
  const params = useParams<{ hubId: string }>();
  const router = useRouter();
  const { token } = useAuth();
  const [hub, setHub] = useState<HubPublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!token || !params.hubId) return;
    fetchHub(params.hubId, token)
      .then(setHub)
      .catch(() => router.push("/dashboard"))
      .finally(() => setLoading(false));
  }, [token, params.hubId, router]);

  async function handleCreate(title: string, content: string) {
    if (!token || !params.hubId || !title.trim()) return;
    setCreating(true);
    try {
      const page = await createPage(
        params.hubId,
        { title: title.trim(), content },
        token
      );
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

  if (!hub) return null;

  return (
    <WikiLayout hubId={params.hubId}>
      <PageEditor
        hubName={hub.name}
        hubId={hub.id}
        token={token}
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
