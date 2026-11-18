"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useActiveHub, useApiClient, useHubPermissions, useRequireAccess } from "@/components/shell";
import { PageEditor } from "@/components/page-editor";
import { PagePicker } from "@/components/page-tree";
import { Icon } from "@/components/ui/icon";

/**
 * Creates a page at the top of the hub, or as a child page of the page named by `?parent=`. Going to the route with
 * another query, as "New Page" in the sidebar does from a child page's form, keeps it mounted, so the form is keyed
 * on the query and starts afresh.
 */
export default function NewPagePage() {
  const queried = useSearchParams().get("parent");
  return <NewPageForm key={queried ?? ""} queried={queried} />;
}

function NewPageForm({ queried }: { queried: string | null }) {
  const router = useRouter();
  const api = useApiClient();
  const { hub, pages, refreshPages } = useActiveHub();
  const { canEditPages } = useHubPermissions();
  const allowed = useRequireAccess(canEditPages, `/hubs/${hub.id}`);
  // A parent in the query that is not a page of the hub is ignored: the page goes to the top.
  const [parentId, setParentId] = useState(() => (pages.some((p) => p.id === queried) ? queried : null));
  const [picking, setPicking] = useState(false);
  const parent = pages.find((p) => p.id === parentId);

  /** Rejections surface in the editor's banner. */
  async function handleCreate(title: string, content: string) {
    const page = await api.pages.create(hub.id, { title, content, parent_id: parent?.id ?? null });
    await refreshPages();
    router.push(`/hubs/${hub.id}/pages/${page.id}`);
  }

  if (!allowed) return null;

  return (
    <>
      <PageEditor
        mode="create"
        hubName={hub.name}
        hubId={hub.id}
        placement={
          <div className="flex items-center gap-2 px-8 pt-3 text-[13px] text-[#737686]">
            <Icon name="account_tree" className="text-[16px]" />
            <span role="status" aria-label="Where the page will stand" className="truncate">
              {parent ? `Under: ${parent.title}` : "Top of the hub"}
            </span>
            <button
              type="button"
              onClick={() => setPicking(true)}
              aria-label="Change where the page will stand"
              className="shrink-0 rounded px-1.5 py-0.5 font-medium text-[#2563EB] hover:bg-[#F1F4FF] transition-colors"
            >
              Change
            </button>
          </div>
        }
        onSave={handleCreate}
        onCancel={() => router.push(`/hubs/${hub.id}`)}
      />
      {picking && (
        <PagePicker
          title="Where the page will stand"
          pages={pages}
          current={parent?.id ?? null}
          onPick={setParentId}
          onClose={() => setPicking(false)}
        />
      )}
    </>
  );
}
