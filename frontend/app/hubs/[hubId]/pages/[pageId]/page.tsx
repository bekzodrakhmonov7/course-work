"use client";

import { useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { WikiLayout, WikiTopbar, WikiSkeleton } from "@/components/wiki-layout";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { useResolveAttachments } from "@/components/use-resolve-attachments";
import { useAttachmentClicks } from "@/components/use-attachment-clicks";
import { sanitizeHtml } from "@/lib/sanitize";
import {
  deletePage,
  fetchHub,
  fetchMyHubRole,
  fetchPage,
  fetchPageVersions,
  restorePageVersion,
  type HubPublic,
  type MyHubRole,
  type PagePublic,
  type PageVersionPublic,
} from "@/lib/api";

export default function PageReaderPage() {
  const params = useParams<{ hubId: string; pageId: string }>();
  const router = useRouter();
  const { token, user } = useAuth();
  const [hub, setHub] = useState<HubPublic | null>(null);
  const [page, setPage] = useState<PagePublic | null>(null);
  const [myRole, setMyRole] = useState<MyHubRole | null>(null);
  const [loading, setLoading] = useState(true);
  const contentRef = useRef<HTMLDivElement>(null);

  // Version dropdown / browsing state
  const [versions, setVersions] = useState<PageVersionPublic[]>([]);
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [versionsLoading, setVersionsLoading] = useState(false);
  const [viewingVersion, setViewingVersion] = useState<PageVersionPublic | null>(null);
  const [contentRevision, setContentRevision] = useState(0);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const displayedTitle = viewingVersion ? viewingVersion.title : page?.title ?? "";
  const displayedContent = viewingVersion ? viewingVersion.content : page?.content ?? "";

  useEffect(() => {
    if (!token || !params.hubId || !params.pageId) return;
    setLoading(true);
    Promise.all([
      fetchHub(params.hubId, token),
      fetchPage(params.hubId, params.pageId, token),
      fetchMyHubRole(params.hubId, token),
    ])
      .then(([h, p, r]) => {
        setHub(h);
        setPage(p);
        setMyRole(r);
      })
      .catch(() => router.push("/dashboard"))
      .finally(() => setLoading(false));
  }, [token, params.hubId, params.pageId, router]);

  // Click outside to close the version dropdown.
  useEffect(() => {
    if (!versionsOpen) return;
    function handleClick(e: MouseEvent) {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(e.target as Node)
      ) {
        setVersionsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [versionsOpen]);

  async function openVersions() {
    if (!token || !params.hubId || !params.pageId) return;
    setVersionsOpen(true);
    if (versions.length === 0) {
      setVersionsLoading(true);
      try {
        const list = await fetchPageVersions(params.hubId, params.pageId, token);
        setVersions(list);
      } catch {
        // ignore; dropdown remains empty
      } finally {
        setVersionsLoading(false);
      }
    }
  }

  async function handleRestore() {
    if (!token || !params.hubId || !params.pageId || !viewingVersion) return;
    try {
      const restored = await restorePageVersion(
        params.hubId,
        params.pageId,
        viewingVersion.id,
        token
      );
      setPage(restored);
      setVersions([]); // force refetch on next dropdown open
      setViewingVersion(null);
    } catch (err) {
      console.error("Restore failed:", err);
    }
  }

  // Resolve attachment:<uuid> placeholders in the rendered HTML.
  // revisionKey changes whenever the displayed content source changes so the hook re-runs.
  useResolveAttachments({
    containerRef: contentRef,
    hubId: params.hubId,
    pageId: params.pageId,
    token,
    attachments: page?.attachments ?? [],
    revision: contentRevision,
  });

  // Proxy attachment downloads through the backend to avoid CORS.
  useAttachmentClicks({
    containerRef: contentRef,
    hubId: params.hubId,
    pageId: params.pageId,
    token,
    ready: !loading && !!page,
  });

  // Bump the revision whenever we switch which version is displayed so the
  // attachment resolver rescans the DOM for any attachment:<uuid> placeholders.
  useEffect(() => {
    setContentRevision((r) => r + 1);
  }, [viewingVersion?.id]);

  if (loading) {
    return (
      <WikiLayout hubId={params.hubId} currentPageId={params.pageId}>
        <WikiSkeleton />
      </WikiLayout>
    );
  }

  if (!hub || !page) return null;

  const tocItems = displayedContent ? extractHeadings(displayedContent) : [];

  return (
    <WikiLayout hubId={params.hubId} currentPageId={params.pageId}>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Hubs", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hub.id}` },
          { label: page.title },
        ]}
        actions={
          !viewingVersion && (user?.role !== "user" || myRole?.role === "admin" || myRole?.role === "editor") ? (
            <div className="flex items-center gap-1">
              <button
                onClick={() => router.push(`/hubs/${hub.id}/pages/${page.id}/edit`)}
                className="p-2 text-[#737686] hover:bg-[#EAEDFF] rounded-full transition-all scale-95 active:opacity-80"
                title="Edit page"
              >
                <Icon name="edit" />
              </button>
              {deleteConfirm ? (
                <div className="flex items-center gap-1">
                  <button
                    onClick={async () => {
                      if (!token) return;
                      setDeleting(true);
                      try {
                        await deletePage(params.hubId, params.pageId, token);
                        router.push(`/hubs/${params.hubId}`);
                      } catch {
                        setDeleting(false);
                        setDeleteConfirm(false);
                      }
                    }}
                    disabled={deleting}
                    className="px-2 py-1 text-xs font-medium text-white bg-[#BA1A1A] rounded-md hover:bg-[#9D1818] transition-colors"
                  >
                    {deleting ? "Deleting..." : "Confirm"}
                  </button>
                  <button
                    onClick={() => setDeleteConfirm(false)}
                    className="px-2 py-1 text-xs font-medium text-[#737686] hover:bg-[#EAEDFF] rounded-md transition-colors"
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <button
                  onClick={() => setDeleteConfirm(true)}
                  className="p-2 text-[#737686] hover:bg-[#FFDAD6] hover:text-[#BA1A1A] rounded-full transition-all scale-95 active:opacity-80"
                  title="Delete page"
                >
                  <Icon name="delete" />
                </button>
              )}
            </div>
          ) : undefined
        }
      />

      <main className="flex flex-1 overflow-hidden">
        <article className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-5xl px-10 py-8">
            <header className="mb-4">
              <h1 className="text-2xl font-bold text-[#0B1C30] mb-3">
                {displayedTitle}
              </h1>
              <div className="flex items-center gap-3 text-sm text-[#737686]">
                <div className="flex items-center gap-1">
                  <Icon name="person" className="text-[16px]" />
                  <span>
                    Written by{" "}
                    <span className="text-[#2563EB] font-medium">
                      {page.created_by?.full_name || page.created_by?.email || "Unknown"}
                    </span>
                  </span>
                </div>
                <span className="mx-2 text-[#C3C6D7]">•</span>
                <div className="flex items-center gap-1">
                  <Icon name="schedule" className="text-[16px]" />
                  <span>Updated {timeAgo(page.updated_at)}</span>
                </div>
                {page.latest_version_number ? (
                  <>
                    <span className="mx-2 text-[#C3C6D7]">•</span>
                    <div className="relative" ref={dropdownRef}>
                      <button
                        onClick={() =>
                          versionsOpen ? setVersionsOpen(false) : openVersions()
                        }
                        className="inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-[#F1F4FF] transition-colors"
                      >
                        <Icon name="history" className="text-[16px]" />
                        <span>v{page.latest_version_number}</span>
                        <Icon name="expand_more" className="text-[16px]" />
                      </button>

                      {versionsOpen && (
                        <div className="absolute left-0 top-full z-20 mt-1 w-64 rounded-xl border border-[#C3C6D7] bg-white shadow-2xl overflow-hidden">
                          <div className="px-3 py-1.5 border-b border-[#C3C6D7] bg-[#F8F9FE]">
                            <span className="text-xs font-semibold uppercase tracking-wider text-[#737686]">
                              Version history
                            </span>
                          </div>
                          {versionsLoading ? (
                            <div className="flex items-center justify-center py-6">
                              <Spinner />
                            </div>
                          ) : (
                            <div className="max-h-80 overflow-y-auto py-1">
                              {versions.map((v) => (
                                <button
                                  key={v.id}
                                  onClick={() => {
                                    setViewingVersion(v);
                                    setVersionsOpen(false);
                                  }}
                                  className={`w-full px-3 py-1.5 text-left hover:bg-[#F1F4FF] transition-colors flex items-center justify-between gap-2 ${
                                    viewingVersion?.id === v.id
                                      ? "bg-[#F1F4FF]"
                                      : ""
                                  }`}
                                >
                                  <div className="min-w-0">
                                    <div className="flex items-center gap-2">
                                      <span className="text-sm font-medium text-[#0B1C30]">
                                        v{v.version_number}
                                      </span>
                                      {v.is_latest && (
                                        <span className="inline-flex items-center rounded-full bg-[#F1F4FF] px-1.5 py-0.5 text-[10px] font-semibold text-[#2563EB] border border-[#C3C6D7]">
                                          Latest
                                        </span>
                                      )}
                                    </div>
                                    <div className="text-xs text-[#737686] truncate">
                                      {v.created_by?.full_name || v.created_by?.email || "Unknown"}
                                      {" "}• {timeAgo(v.created_at)}
                                    </div>
                                  </div>
                                  {viewingVersion?.id === v.id && (
                                    <Icon name="check" className="text-[#2563EB] text-[16px] shrink-0" />
                                  )}
                                </button>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  </>
                ) : null}
              </div>
            </header>

            {viewingVersion && !viewingVersion.is_latest && (
              <div className="mb-4 rounded-lg border border-[#C3C6D7] bg-[#F8F9FE] px-3 py-2 flex items-center justify-between gap-4">
                <div className="text-sm text-[#0B1C30]">
                  Viewing version{" "}
                  <span className="font-semibold">v{viewingVersion.version_number}</span>
                  {" "}from {timeAgo(viewingVersion.created_at)} — not the latest.
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    onClick={handleRestore}
                    className="inline-flex items-center justify-center rounded-md bg-[#2563EB] px-3 py-1.5 text-sm font-medium text-white hover:bg-[#1D4ED8] active:scale-[0.98] transition-all"
                  >
                    Restore this version
                  </button>
                  <button
                    onClick={() => setViewingVersion(null)}
                    className="inline-flex items-center justify-center rounded-md bg-white border border-[#C3C6D7] px-3 py-1.5 text-sm font-medium text-[#0B1C30] hover:bg-[#F1F4FF] active:scale-[0.98] transition-all"
                  >
                    Back to latest
                  </button>
                </div>
              </div>
            )}

            <hr className="border-[#C3C6D7] mb-4" />

            <div ref={contentRef} className="prose-content">
              {displayedContent ? (
                <div dangerouslySetInnerHTML={{ __html: sanitizeHtml(displayedContent) }} />
              ) : (
                <p className="text-[#737686] italic">No content yet.</p>
              )}
            </div>

            <footer className="mt-8 pt-4 border-t border-[#C3C6D7] flex justify-between items-center text-sm text-[#737686]">
              <span>&copy; 2024 Course Work</span>
            </footer>
          </div>
        </article>

        {tocItems.length > 0 && (
          <aside className="hidden w-48 shrink-0 border-l border-[#C3C6D7] p-3 xl:block">
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#737686]">
              On this page
            </h3>
            <nav className="space-y-1">
              {tocItems.map((item, i) => (
                <a
                  key={i}
                  href={item.id}
                  className="block text-[13px] text-[#737686] hover:text-[#0B1C30] transition-colors"
                  style={{ paddingLeft: `${(item.level - 1) * 12}px` }}
                >
                  {item.text}
                </a>
              ))}
            </nav>
          </aside>
        )}
      </main>
    </WikiLayout>
  );
}

function extractHeadings(html: string): { id: string; text: string; level: number }[] {
  const items: { id: string; text: string; level: number }[] = [];
  const regex = /<h([1-6])(?:\s+[^>]*)?>(.*?)<\/h\1>/gi;
  let match;
  while ((match = regex.exec(html)) !== null) {
    const level = parseInt(match[1]);
    const text = match[2].replace(/<[^>]*>/g, "");
    const id = text.toLowerCase().replace(/\s+/g, "-").replace(/[^a-z0-9-]/g, "");
    items.push({ id: `#${id}`, text, level });
  }
  return items;
}

function timeAgo(dateStr: string): string {
  const now = Date.now();
  const date = new Date(dateStr).getTime();
  const diff = now - date;
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(dateStr).toLocaleDateString();
}
