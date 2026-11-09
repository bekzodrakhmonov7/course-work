"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useApi } from "@/components/auth-provider";
import { WikiLayout, WikiTopbar, WikiSkeleton } from "@/components/wiki-layout";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { timeAgo } from "@/lib/utils";
import {
  ApiError,
  describeError,
  type HubPublic,
  type PagePublic,
} from "@/lib/api";

export default function HubDashboardPage() {
  const params = useParams<{ hubId: string }>();
  const router = useRouter();
  const api = useApi();
  const [hub, setHub] = useState<HubPublic | null>(null);
  const [pages, setPages] = useState<PagePublic[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<ApiError | null>(null);

  useEffect(() => {
    if (!api || !params.hubId) return;
    setLoading(true);
    setLoadError(null);
    Promise.all([api.hubs.get(params.hubId), api.pages.list(params.hubId)])
      .then(([h, p]) => {
        setHub(h);
        setPages(p);
      })
      .catch((err) =>
        setLoadError(
          err instanceof ApiError ? err : new ApiError(describeError(err, "Failed to load hub"), 0, "unknown")
        )
      )
      .finally(() => setLoading(false));
  }, [api, params.hubId]);

  if (loading) {
    return (
      <WikiLayout hubId={params.hubId}>
        <WikiSkeleton />
      </WikiLayout>
    );
  }

  if (loadError) {
    return (
      <WikiLayout hubId={params.hubId}>
        <main className="flex-1 p-6">
          <ErrorBanner message={loadError.message} />
          {loadError.kind === "not_found" && (
            <Link href="/dashboard" className="mt-4 inline-block text-sm font-medium text-[#2563EB] hover:underline">
              Back to dashboard
            </Link>
          )}
        </main>
      </WikiLayout>
    );
  }

  if (!hub) return null;

  return (
    <WikiLayout hubId={params.hubId}>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Hubs", href: "/dashboard" },
          { label: hub.name },
        ]}
        actions={
          <div className="flex items-center gap-2">
            <Link
              href="/chat"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#737686] transition-colors hover:bg-[#F1F4FF] hover:text-[#2563EB]"
              title="Chat"
            >
              <Icon name="chat" className="text-[20px]" />
            </Link>
            <Link
              href={`/hubs/${hub.id}/settings`}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#737686] transition-colors hover:bg-[#F1F4FF] hover:text-[#2563EB]"
              title="Hub settings"
            >
              <Icon name="settings" className="text-[20px]" />
            </Link>
            <Button
              size="sm"
              onClick={() => router.push(`/hubs/${hub.id}/pages/new`)}
              className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white"
            >
              <Icon name="add" className="text-[16px] mr-1" />
              New Page
            </Button>
          </div>
        }
      />

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto bg-[#F8F9FF]">
        <div className="max-w-[1280px] mx-auto px-4 py-5">
          {/* Welcome Card */}
          <section className="bg-white border border-[#C3C6D7] rounded-xl p-4 shadow-sm flex flex-col md:flex-row items-start gap-4 overflow-hidden relative mb-4">
            <div className="absolute -right-12 -top-12 w-48 h-48 bg-[#2563EB]/5 rounded-full blur-3xl" />
            <div className="w-10 h-10 bg-[#DBE1FF] flex items-center justify-center rounded-xl shrink-0">
              <Icon name="school" className="text-[#2563EB] text-[24px]" />
            </div>
            <div className="space-y-1">
              <h1 className="text-xl font-bold text-[#0B1C30]">{hub.name}</h1>
              {hub.description ? (
                <p className="text-sm text-[#505F76] max-w-2xl">{hub.description}</p>
              ) : (
                <p className="text-sm text-[#737686] italic max-w-2xl">No description</p>
              )}
            </div>
          </section>

          <div className="space-y-3">
            <div className="flex items-baseline justify-between">
              <h2 className="text-base font-semibold text-[#0B1C30]">
                Pages <span className="text-[#505F76] font-normal text-sm ml-2">({pages.length})</span>
              </h2>
            </div>

            {pages.length === 0 ? (
              <div className="bg-white border border-[#C3C6D7] rounded-xl p-8 text-center">
                <Icon name="description" className="mx-auto mb-3 text-3xl text-[#737686]" />
                <h3 className="text-lg font-semibold text-[#0B1C30]">No pages yet</h3>
                <p className="mt-1 text-[13px] text-[#737686]">
                  Create the first page to start building your knowledge base.
                </p>
                <Button
                  className="mt-4 bg-[#2563EB] hover:bg-[#1D4ED8] text-white"
                  onClick={() => router.push(`/hubs/${hub.id}/pages/new`)}
                >
                  <Icon name="add" className="text-sm mr-1" />
                  New Page
                </Button>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {pages.map((page) => (
                  <Link
                    key={page.id}
                    href={`/hubs/${hub.id}/pages/${page.id}`}
                    className="group bg-white border border-[#C3C6D7] rounded-xl p-3 hover:shadow-md transition-shadow cursor-pointer"
                  >
                    <div className="flex items-start gap-3">
                      <div className="w-7 h-7 bg-[#EAEDFF] flex items-center justify-center rounded-lg shrink-0 group-hover:bg-[#DBE1FF] transition-colors">
                        <Icon name="description" className="text-[#2563EB] text-[18px]" />
                      </div>
                      <div className="space-y-1 overflow-hidden">
                        <h3 className="text-sm font-semibold text-[#0B1C30] group-hover:text-[#2563EB] transition-colors truncate">
                          {page.title}
                        </h3>
                        <p className="text-xs text-[#505F76] line-clamp-2">
                          {page.content
                            ? page.content.replace(/<[^>]*>/g, "").slice(0, 120) + (page.content.length > 120 ? "..." : "")
                            : "No content yet"}
                        </p>
                        <div className="pt-1 flex items-center text-xs text-[#737686]">
                          <Icon name="history" className="text-[14px] mr-1" />
                          {timeAgo(page.updated_at)}
                        </div>
                      </div>
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </div>
      </main>
    </WikiLayout>
  );
}
