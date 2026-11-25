"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import { useActiveHub, useHubPermissions, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { timeAgo } from "@/lib/utils";
import { plainTextPreview } from "@/components/page-content";

/** A hub's home: its name and description as a plain header, then its pages, last changed first. */
export default function HubDashboardPage() {
  const router = useRouter();
  const { hub, pages } = useActiveHub();
  const { canEditPages } = useHubPermissions();
  const newPage = () => router.push(`/hubs/${hub.id}/pages/new`);
  const recent = [...pages].sort((a, b) => b.updated_at.localeCompare(a.updated_at));

  return (
    <>
      <WikiTopbar
        breadcrumbs={[{ label: hub.name }]}
        actions={
          canEditPages ? (
            <Button size="sm" onClick={newPage}>
              <Icon name="add" className="text-[16px]" />
              New Page
            </Button>
          ) : undefined
        }
      />

      <main className="flex-1 overflow-y-auto bg-white">
        <div className="mx-auto max-w-[880px] px-8 py-8">
          <header className="mb-8">
            <h1 className="text-xl font-semibold text-fg">{hub.name}</h1>
            {hub.description ? (
              <p className="mt-1 max-w-2xl text-sm text-fg-muted">{hub.description}</p>
            ) : (
              <p className="mt-1 text-sm text-fg-subtle">No description</p>
            )}
          </header>

          {pages.length === 0 ? (
            <div className="rounded-lg border border-dashed border-line-strong px-6 py-10 text-center">
              <Icon name="description" className="mb-2 text-[24px] text-fg-subtle" />
              <h2 className="text-sm font-medium text-fg">No pages yet</h2>
              <p className="mt-0.5 text-sm text-fg-muted">Create the first page to start building your knowledge base.</p>
              {canEditPages && (
                <Button className="mt-4" onClick={newPage}>
                  <Icon name="add" className="text-[16px]" />
                  New Page
                </Button>
              )}
            </div>
          ) : (
            <section>
              <h2 className="mb-2 flex items-baseline gap-2 text-sm font-medium text-fg-muted">
                Pages <span className="text-xs font-normal text-fg-subtle">{pages.length}</span>
              </h2>
              <ul className="border-t border-line">
                {recent.map((page) => (
                  <li key={page.id}>
                    <Link
                      href={`/hubs/${hub.id}/pages/${page.id}`}
                      className="group flex items-center gap-3 border-b border-line px-1 py-2.5 transition-colors hover:bg-surface-subtle"
                    >
                      <Icon name="description" className="shrink-0 text-[16px] text-fg-subtle" />
                      <div className="min-w-0 flex-1">
                        <h3 className="truncate text-sm font-medium text-fg">{page.title}</h3>
                        <p className="truncate text-xs text-fg-muted">
                          {plainTextPreview(page.content, 120) || "No content yet"}
                        </p>
                      </div>
                      <span className="shrink-0 text-xs text-fg-subtle">{timeAgo(page.updated_at)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </main>
    </>
  );
}
