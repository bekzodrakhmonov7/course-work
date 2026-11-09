"use client";

import { useRouter } from "next/navigation";
import { useApi } from "@/components/auth-provider";
import { useActiveHub } from "@/components/shell";
import { PageEditor } from "@/components/page-editor";

export default function NewPagePage() {
  const router = useRouter();
  const api = useApi();
  const { hub, refreshPages } = useActiveHub();

  /** Rejections surface in the editor's banner. */
  async function handleCreate(title: string, content: string) {
    if (!api) throw new Error("Not signed in");
    const page = await api.pages.create(hub.id, { title, content });
    await refreshPages();
    router.push(`/hubs/${hub.id}/pages/${page.id}`);
  }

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
