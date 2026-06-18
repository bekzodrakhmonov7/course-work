"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { PageEditor } from "@/components/page-editor";
import { WikiLayout, WikiSkeleton } from "@/components/wiki-layout";
import { Icon } from "@/components/ui/icon";
import {
  fetchHub,
  fetchPage,
  updatePage,
  type HubPublic,
  type PagePublic,
} from "@/lib/api";

export default function PageEditorPage() {
  const params = useParams<{ hubId: string; pageId: string }>();
  const router = useRouter();
  const { token } = useAuth();
  const [hub, setHub] = useState<HubPublic | null>(null);
  const [page, setPage] = useState<PagePublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!token || !params.hubId || !params.pageId) return;
    setLoading(true);
    Promise.all([
      fetchHub(params.hubId, token),
      fetchPage(params.hubId, params.pageId, token),
    ])
      .then(([h, p]) => {
        setHub(h);
        setPage(p);
      })
      .catch(() => router.push("/dashboard"))
      .finally(() => setLoading(false));
  }, [token, params.hubId, params.pageId, router]);

  async function handleSave(title: string, content: string) {
    if (!token || !params.hubId || !params.pageId) return;
    setSaving(true);
    try {
      await updatePage(params.hubId, params.pageId, { title, content }, token);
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
        token={token}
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
