"use client";

import { useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { WikiLayout, WikiTopbar, WikiSkeleton } from "@/components/wiki-layout";
import { Icon } from "@/components/ui/icon";
import { useResolveAttachments } from "@/components/use-resolve-attachments";
import {
  fetchHub,
  fetchPage,
  type HubPublic,
  type PagePublic,
} from "@/lib/api";

export default function PageReaderPage() {
  const params = useParams<{ hubId: string; pageId: string }>();
  const router = useRouter();
  const { token } = useAuth();
  const [hub, setHub] = useState<HubPublic | null>(null);
  const [page, setPage] = useState<PagePublic | null>(null);
  const [loading, setLoading] = useState(true);
  const contentRef = useRef<HTMLDivElement>(null);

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

  useResolveAttachments({
    containerRef: contentRef,
    hubId: params.hubId,
    pageId: params.pageId,
    token,
    attachments: page?.attachments ?? [],
  });

  if (loading) {
    return (
      <WikiLayout hubId={params.hubId} currentPageId={params.pageId}>
        <WikiSkeleton />
      </WikiLayout>
    );
  }

  if (!hub || !page) return null;

  const tocItems = page.content
    ? extractHeadings(page.content)
    : [];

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
          <div className="flex items-center gap-1">
            <button
              onClick={() => router.push(`/hubs/${hub.id}/pages/${page.id}/edit`)}
              className="p-2 text-[#737686] hover:bg-[#EAEDFF] rounded-full transition-all scale-95 active:opacity-80"
            >
              <Icon name="edit" />
            </button>
          </div>
        }
      />

      <main className="flex flex-1 overflow-hidden">
        <article className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-[768px] px-16 py-12">
            <header className="mb-10">
              <h1 className="text-4xl font-bold text-[#0B1C30] mb-4">
                {page.title}
              </h1>
              <div className="flex items-center gap-3 text-sm text-[#737686]">
                <div className="flex items-center gap-1">
                  <Icon name="person" className="text-[18px]" />
                  <span>
                    Written by{" "}
                    <span className="text-[#2563EB] font-medium">
                      {page.created_by?.full_name || page.created_by?.email || "Unknown"}
                    </span>
                  </span>
                </div>
                <span className="mx-2 text-[#C3C6D7]">•</span>
                <div className="flex items-center gap-1">
                  <Icon name="schedule" className="text-[18px]" />
                  <span>Updated {timeAgo(page.updated_at)}</span>
                </div>
              </div>
            </header>

            <hr className="border-[#C3C6D7] mb-10" />

            <div ref={contentRef} className="prose-content">
              {page.content ? (
                <div dangerouslySetInnerHTML={{ __html: page.content }} />
              ) : (
                <p className="text-[#737686] italic">No content yet.</p>
              )}
            </div>

            <footer className="mt-16 pt-8 border-t border-[#C3C6D7] flex justify-between items-center text-sm text-[#737686]">
              <span>&copy; 2024 Course Work</span>
            </footer>
          </div>
        </article>

        {tocItems.length > 0 && (
          <aside className="hidden w-56 shrink-0 border-l border-[#C3C6D7] p-4 xl:block">
            <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-[#737686]">
              On this page
            </h3>
            <nav className="space-y-1">
              {tocItems.map((item, i) => (
                <a
                  key={i}
                  href={item.id}
                  className="block text-sm text-[#737686] hover:text-[#0B1C30] transition-colors"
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
