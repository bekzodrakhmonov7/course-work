"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { useAuth } from "@/components/auth-provider";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";
import {
  deleteChatSession,
  fetchHubs,
  fetchHubPages,
  listChatSessions,
  type ChatSessionPublic,
  type HubPublic,
  type PagePublic,
} from "@/lib/api";

interface WikiLayoutProps {
  children: React.ReactNode;
  hubId?: string;
  currentPageId?: string;
}

export function WikiSkeleton() {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-[#F8F9FF]">
      <Spinner className="h-8 w-8" />
    </div>
  );
}

export function WikiSidebar({
  hubId,
  currentPageId,
  onNewPage,
}: {
  hubId?: string;
  currentPageId?: string;
  onNewPage?: () => void;
}) {
  const { token, user, clearSession } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const activeSessionId = searchParams.get("session");
  const [hubs, setHubs] = useState<HubPublic[]>([]);
  const [pages, setPages] = useState<PagePublic[]>([]);
  const [chatSessions, setChatSessions] = useState<ChatSessionPublic[]>([]);
  const [expandedHubs, setExpandedHubs] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    fetchHubs(token)
      .then((h) => {
        setHubs(h);
        if (h.length > 0) {
          setExpandedHubs(new Set(h.map((x) => x.id)));
        }
      })
      .finally(() => setLoading(false));
  }, [token]);

  useEffect(() => {
    if (!token || !hubId) return;
    fetchHubPages(hubId, token).then(setPages).catch(() => {});
  }, [token, hubId]);

  // Fetch hub-scoped chat sessions when inside a hub
  useEffect(() => {
    if (!token || !hubId) {
      setChatSessions([]);
      return;
    }
    listChatSessions(token, hubId)
      .then(setChatSessions)
      .catch(() => setChatSessions([]));
  }, [token, hubId, pathname]);

  function toggleHub(id: string) {
    setExpandedHubs((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }

  async function handleDeleteChatSession(
    sessionId: string,
    e: React.MouseEvent
  ) {
    e.preventDefault();
    e.stopPropagation();
    if (!token) return;
    try {
      await deleteChatSession(sessionId, token);
      setChatSessions((prev) => prev.filter((s) => s.id !== sessionId));
    } catch (err) {
      console.error("Failed to delete chat session:", err);
    }
  }

  return (
    <aside className="flex h-dvh w-[220px] flex-col border-r border-[#C3C6D7] bg-[#F2F3FF] overflow-y-auto">
      <div className="p-4">
        <Link href="/dashboard" className="block mb-5">
          <Image src="/logo.svg" alt="Course Work" width={40} height={40} className="object-contain" />
        </Link>
        <h1 className="text-base font-bold text-[#0B1C30] mb-1">Wiki Directory</h1>
        <p className="text-[13px] text-[#737686] mb-4">Academic Workspace</p>
        <button
          onClick={onNewPage}
          className="w-full mb-5 bg-[#2563EB] text-white py-1.5 px-3 rounded-lg text-[13px] font-semibold flex items-center justify-center gap-2 hover:opacity-90 transition-all"
        >
          <Icon name="add" className="text-sm" />
          New Page
        </button>

        <nav className="space-y-1">
          {/* Home */}
          <Link
            href="/dashboard"
            className="flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg"
          >
            <Icon name="home" className="text-[18px]" />
            <span className="text-[13px] font-medium">Home</span>
          </Link>

          {/* Chat — hub-scoped when inside a hub, global otherwise */}
          <Link
            href={hubId ? `/hubs/${hubId}/chat` : "/chat"}
            className={cn(
              "flex items-center gap-3 transition-all px-3 py-1.5 rounded-lg",
              pathname?.includes("/chat")
                ? "text-[#2563EB] font-medium bg-[#EAEDFF]"
                : "text-[#737686] hover:bg-[#EAEDFF]"
            )}
          >
            <Icon name="chat" className="text-[18px]" />
            <span className="text-[13px] font-medium">Chat</span>
          </Link>

          {/* Hub-scoped chat sessions (shown when inside a hub) */}
          {hubId && pathname?.includes("/chat") && (
            <div className="ml-6 border-l border-[#C3C6D7]">
              {chatSessions.length > 0 ? (
                chatSessions.map((session) => (
                  <Link
                    key={session.id}
                    href={`/hubs/${hubId}/chat?session=${session.id}`}
                    className={cn(
                      "group flex items-center justify-between px-3 py-1 text-[13px] transition-all",
                      activeSessionId === session.id
                        ? "text-[#2563EB] font-bold border-l-4 border-[#2563EB] bg-[#2563EB]/10"
                        : "text-[#737686] hover:bg-[#EAEDFF]"
                    )}
                  >
                    <span className="truncate flex-1">
                      {session.title || "New chat"}
                    </span>
                    <button
                      onClick={(e) => handleDeleteChatSession(session.id, e)}
                      className="opacity-0 group-hover:opacity-100 p-0.5 hover:bg-[#E2E8F0] rounded transition-opacity shrink-0"
                    >
                      <Icon name="delete" className="text-[14px] text-[#94A3B8]" />
                    </button>
                  </Link>
                ))
              ) : (
                <p className="px-3 py-1 text-xs text-[#737686]">
                  No chats yet
                </p>
              )}
            </div>
          )}

          {/* Hubs Section */}
          <div className="mt-4">
            <div className="flex items-center gap-2 px-3 py-1 text-xs font-semibold text-[#737686] uppercase tracking-wider">
              Hubs
            </div>
            <div className="pl-3 space-y-1">
              {loading ? (
                <div className="flex justify-center py-4">
                  <Spinner className="h-4 w-4" />
                </div>
              ) : (
                hubs.map((hub) => {
                  const isExpanded = expandedHubs.has(hub.id);
                  const isActive = hub.id === hubId;
                  return (
                    <div key={hub.id}>
                        <button
                        onClick={() => toggleHub(hub.id)}
                        className={cn(
                          "flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] transition-colors",
                          isActive
                            ? "text-[#2563EB] font-medium"
                            : "text-[#737686] hover:bg-[#EAEDFF]"
                        )}
                      >
                        <Icon name="folder" className="text-[16px] shrink-0" />
                        <span className="truncate">{hub.name}</span>
                      </button>
                      {isExpanded && hub.id === hubId && (
                        <div className="ml-6 border-l border-[#C3C6D7]">
                          {pages.length > 0 ? (
                            pages.map((page) => (
                              <Link
                                key={page.id}
                                href={`/hubs/${hub.id}/pages/${page.id}`}
                                className={cn(
                                  "flex items-center gap-3 px-3 py-1 text-[13px] transition-all",
                                  page.id === currentPageId
                                    ? "text-[#2563EB] font-bold border-l-4 border-[#2563EB] bg-[#2563EB]/10"
                                    : "text-[#737686] hover:bg-[#EAEDFF]"
                                )}
                              >
                                <span className="truncate">{page.title}</span>
                              </Link>
                            ))
                          ) : (
                            <p className="px-3 py-1 text-xs text-[#737686]">
                              No pages yet
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
              </div>
            </div>

            {/* Admin Section */}
            {user?.is_superuser && (
              <div className="mt-4">
                <div className="flex items-center gap-2 px-3 py-1 text-xs font-semibold text-[#737686] uppercase tracking-wider">
                  Admin
                </div>
                <div className="pl-3 space-y-1">
                  <Link
                    href="/admin/users"
                    className="flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg"
                  >
                    <Icon name="people" className="text-[18px]" />
                    <span className="text-[13px] font-medium">Users</span>
                  </Link>
                  <Link
                    href="/admin/groups"
                    className="flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg"
                  >
                    <Icon name="groups" className="text-[18px]" />
                    <span className="text-[13px] font-medium">Groups</span>
                  </Link>
                </div>
              </div>
            )}

            <div className="mt-4">
              <div className="flex items-center gap-2 px-3 py-1 text-xs font-semibold text-[#737686] uppercase tracking-wider">
                Settings
              </div>
              <div className="pl-3 space-y-1">
                <Link
                  href="/settings/ai"
                  className="flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg"
                >
                  <Icon name="settings" className="text-[18px]" />
                  <span className="text-[13px] font-medium">AI Settings</span>
                </Link>
              </div>
            </div>
          </nav>
        </div>

      <div className="mt-auto p-4 border-t border-[#C3C6D7]">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-full bg-[#2563EB] text-xs font-bold text-white">
            {user?.full_name?.charAt(0)?.toUpperCase() || user?.email?.charAt(0)?.toUpperCase() || "?"}
          </div>
          <div className="flex-1 truncate text-xs text-[#737686]">
            {user?.full_name || user?.email}
          </div>
          <button
            onClick={() => {
              clearSession();
              router.push("/login");
            }}
            className="rounded p-1 text-[#737686] hover:bg-[#EAEDFF]"
            title="Sign out"
          >
            <Icon name="logout" className="text-sm" />
          </button>
        </div>
      </div>
    </aside>
  );
}

export function WikiTopbar({
  breadcrumbs,
  actions,
}: {
  breadcrumbs: { label: string; href?: string }[];
  actions?: React.ReactNode;
}) {
  return (
    <header className="flex h-12 items-center justify-between border-b border-[#C3C6D7] bg-[#F8F9FF] px-4">
      <nav className="flex items-center gap-2 text-[13px] text-[#737686]">
        {breadcrumbs.map((crumb, i) => (
          <span key={i} className="flex items-center gap-2">
            {i > 0 && <Icon name="chevron_right" className="text-sm text-[#737686]" />}
            {crumb.href ? (
              <Link
                href={crumb.href}
                className="hover:text-[#2563EB] transition-colors"
              >
                {crumb.label}
              </Link>
            ) : (
              <span className="text-[#0B1C30] font-medium truncate max-w-[200px]">
                {crumb.label}
              </span>
            )}
          </span>
        ))}
      </nav>
      <div className="flex items-center gap-2">
        {actions && <div className="flex items-center gap-1">{actions}</div>}
      </div>
    </header>
  );
}



export function WikiLayout({ children, hubId, currentPageId }: WikiLayoutProps) {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) {
      router.push("/login");
    }
  }, [user, isLoading, router]);

  if (isLoading) return <WikiSkeleton />;
  if (!user) return null;

  return (
    <div className="flex h-dvh overflow-hidden bg-[#F8F9FF]">
      <WikiSidebar
        hubId={hubId}
        currentPageId={currentPageId}
        onNewPage={() => {
          if (hubId) {
            router.push(`/hubs/${hubId}/pages/new`);
          }
        }}
      />
      <div className="flex flex-1 flex-col overflow-hidden">
        {children}
      </div>
    </div>
  );
}
