"use client";

import { useRouter } from "next/navigation";
import { useActiveHub, useApiClient, useHubPermissions, useRequireAccess } from "@/components/shell";
import { PageEditor } from "@/components/page-editor";

export default function NewPagePage() {
  const router = useRouter();
  const api = useApiClient();
  const { hub, refreshPages } = useActiveHub();
  const { canEditPages } = useHubPermissions();
  const allowed = useRequireAccess(canEditPages, `/hubs/${hub.id}`);

  /** Rejections surface in the editor's banner. */
  async function handleCreate(title: string, content: string) {
    const page = await api.pages.create(hub.id, { title, content });
    await refreshPages();
    router.push(`/hubs/${hub.id}/pages/${page.id}`);
  }

  if (!allowed) return null;

  return (
    <PageEditor
      mode="create"
      hubName={hub.name}
      hubId={hub.id}
      onSave={handleCreate}
      onCancel={() => router.push(`/hubs/${hub.id}`)}
    />
  );
}
