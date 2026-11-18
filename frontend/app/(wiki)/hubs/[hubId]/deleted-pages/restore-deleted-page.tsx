"use client";

import { useRouter } from "next/navigation";
import { useActiveHub, useApiClient } from "@/components/shell";
import { FormModal } from "@/components/ui/form-modal";
import type { DeletedPagePublic } from "@/lib/api";

/**
 * The confirmation of restoring a deleted page: what comes back with it and, when its parent is still deleted, that it
 * will stand at the top of the hub. Restoring lands on the restored page; a refusal surfaces in the modal's banner.
 */
export function RestoreDeletedPageModal({ deleted, onClose }: { deleted: DeletedPagePublic; onClose: () => void }) {
  const router = useRouter();
  const api = useApiClient();
  const { hub, refreshPages } = useActiveHub();

  async function restore() {
    const page = await api.deletedPages.restore(hub.id, deleted.id);
    await refreshPages();
    router.push(`/hubs/${hub.id}/pages/${page.id}`);
  }

  return (
    <FormModal
      title="Restore page"
      isOpen
      onClose={onClose}
      onSubmit={restore}
      submitLabel="Restore"
      pendingLabel="Restoring..."
      errorFallback="Failed to restore page"
    >
      <p className="text-sm text-[#434655]">
        Restore “{deleted.title}”
        {deleted.pages_under > 0 && ` and the ${pagesUnder(deleted.pages_under).toLowerCase()}`}?
        {deleted.parent_is_deleted && " Its parent page is still deleted, so it will stand at the top of the hub."}
      </p>
    </FormModal>
  );
}

export function daysLeftSays(days: number): string {
  return `${days} day${days === 1 ? "" : "s"} left`;
}

export function pagesUnder(count: number): string {
  if (count === 0) return "No pages under it";
  return `${count} page${count === 1 ? "" : "s"} under it`;
}
