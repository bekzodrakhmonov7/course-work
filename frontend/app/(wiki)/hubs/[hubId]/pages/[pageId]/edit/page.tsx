"use client";

import { useRouter } from "next/navigation";
import { useActiveHub, useActivePage, useApiClient, useHubPermissions, useRequireAccess } from "@/components/shell";
import { PageEditor } from "@/components/page-editor";
import { isApiError } from "@/lib/api";

// A deleted page answers as one that does not exist, so a save cannot tell which it met.
const NO_LONGER_AVAILABLE =
  "This page is no longer available and may have been deleted. Copy your text before leaving.";

export default function PageEditorPage() {
  const router = useRouter();
  const api = useApiClient();
  const { hub, refreshPages } = useActiveHub();
  const { page, replace } = useActivePage();
  const { canEditPages } = useHubPermissions();
  const allowed = useRequireAccess(canEditPages, `/hubs/${hub.id}/pages/${page.id}`);

  /** Rejections surface in the editor's banner, the text staying in the editor. */
  async function handleSave(title: string, content: string) {
    const updated = await api.pages.update(hub.id, page.id, { title, content }).catch((err: unknown) => {
      throw isApiError(err, "not_found") ? new Error(NO_LONGER_AVAILABLE) : err;
    });
    replace(updated); // the reader opens without a second load
    await refreshPages();
    router.push(`/hubs/${hub.id}/pages/${page.id}`);
  }

  function handleCancel() {
    router.push(`/hubs/${hub.id}/pages/${page.id}`);
  }

  if (!allowed) return null;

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
