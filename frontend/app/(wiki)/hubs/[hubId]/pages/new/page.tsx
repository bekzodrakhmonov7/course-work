"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApi } from "@/components/auth-provider";
import { useActiveHub } from "@/components/shell";
import { PageEditor } from "@/components/page-editor";
import { Icon } from "@/components/ui/icon";

export default function NewPagePage() {
  const router = useRouter();
  const api = useApi();
  const { hub, refreshPages } = useActiveHub();
  const [creating, setCreating] = useState(false);

  async function handleCreate(title: string, content: string) {
    if (!api || !title.trim()) return;
    setCreating(true);
    try {
      const page = await api.pages.create(hub.id, { title: title.trim(), content });
      await refreshPages();
      router.push(`/hubs/${hub.id}/pages/${page.id}`);
    } catch (err) {
      console.error("Failed to create page:", err);
      throw err;
    } finally {
      setCreating(false);
    }
  }

  function handleCancel() {
    router.push(`/hubs/${hub.id}`);
  }

  return (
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
  );
}
