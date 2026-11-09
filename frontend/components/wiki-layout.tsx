"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { useApi, useAuth } from "@/components/auth-provider";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";
import type { ChatSessionPublic, HubPublic, PagePublic } from "@/lib/api";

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
  const { user, signOut } = useAuth();
  const api = useApi();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const activeSessionId = searchParams.get("session");
  const showChatSessions = hubId ? pathname?.includes("/chat") : pathname?.startsWith("/chat");
  const [hubs, setHubs] = useState<HubPublic[]>([]);
  const [pages, setPages] = useState<PagePublic[]>([]);
  const [chatSessions, setChatSessions] = useState<ChatSessionPublic[]>([]);
  const [expandedHubs, setExpandedHubs] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => {
    const saved = localStorage.getItem("course_work_sidebar_collapsed");
    if (saved === "true") setCollapsed(true);
  }, []);

  function toggleCollapsed() {
    setCollapsed((prev) => {
      const next = !prev;
      localStorage.setItem("course_work_sidebar_collapsed", String(next));
      return next;
    });
  }

  useEffect(() => {
    if (!api) return;
    setLoading(true);
    api.hubs
      .list()
      .then((h) => {
        setHubs(h);
        if (h.length > 0) {
          setExpandedHubs(new Set(h.map((x) => x.id)));
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [api]);

  useEffect(() => {
    if (!api || !hubId) return;
    api.pages.list(hubId).then(setPages).catch(() => {});
  }, [api, hubId]);

  // Fetch chat sessions (hub-scoped or global depending on context).
  useEffect(() => {
    if (!api) return;
    if (hubId) {
      api.chat.listSessions(hubId).then(setChatSessions).catch(() => setChatSessions([]));
    } else if (pathname?.startsWith("/chat")) {
      api.chat.listSessions().then(setChatSessions).catch(() => setChatSessions([]));
    } else {
      setChatSessions([]);
    }
  }, [api, hubId, pathname]);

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
    if (!api) return;
    try {
      await api.chat.deleteSession(sessionId);
      setChatSessions((prev) => prev.filter((s) => s.id !== sessionId));
    } catch (err) {
      console.error("Failed to delete chat session:", err);
    }
  }

  return (
    <aside
      className={cn(
        "flex h-dvh flex-col border-r border-[#C3C6D7] bg-[#F2F3FF] overflow-y-auto transition-all duration-200",
        collapsed ? "w-14" : "w-[220px]"
      )}
    >
      <div className={cn("p-4", collapsed && "px-2 py-3")}>
        {/* Logo + collapse toggle */}
        <div className={cn("flex items-center mb-5", collapsed ? "justify-center" : "justify-between")}>
          <Link href="/dashboard" className={cn(collapsed && "hidden")}>
            <Image src="/logo.svg" alt="Course Work" width={40} height={40} className="object-contain" />
          </Link>
          {collapsed && (
            <Link href="/dashboard" className="flex items-center justify-center">
              <Image src="/logo.svg" alt="Course Work" width={24} height={24} className="object-contain" />
            </Link>
          )}
          {!collapsed && (
            <button
              onClick={toggleCollapsed}
              className="p-1 text-[#737686] hover:bg-[#EAEDFF] rounded-lg transition-colors"
              title="Collapse sidebar"
            >
              <Icon name="menu_open" className="text-[18px]" />
            </button>
          )}
        </div>

        {!collapsed && (
          <>
            <h1 className="text-base font-bold text-[#0B1C30] mb-1">Wiki Directory</h1>
            <p className="text-[13px] text-[#737686] mb-4">Academic Workspace</p>
          </>
        )}

        {/* New Page button */}
        <button
          onClick={onNewPage}
          title="New Page"
          className={cn(
            "w-full mb-5 bg-[#2563EB] text-white py-1.5 rounded-lg text-[13px] font-semibold flex items-center hover:opacity-90 transition-all",
            collapsed ? "justify-center px-2" : "justify-center gap-2 px-3"
          )}
        >
          <Icon name="add" className="text-sm" />
          {!collapsed && <span>New Page</span>}
        </button>

        <nav className="space-y-1">
          {/* Home */}
          <Link
            href="/dashboard"
            title="Home"
            className={cn(
              "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
              collapsed && "justify-center px-2"
            )}
          >
            <Icon name="home" className="text-[18px]" />
            {!collapsed && <span className="text-[13px] font-medium">Home</span>}
          </Link>

          {/* Chat — hub-scoped when inside a hub, global otherwise */}
          <Link
            href={hubId ? `/hubs/${hubId}/chat` : "/chat"}
            title="Chat"
            className={cn(
              "flex items-center gap-3 transition-all px-3 py-1.5 rounded-lg",
              collapsed ? "justify-center px-2" : "",
              pathname?.includes("/chat")
                ? "text-[#2563EB] font-medium bg-[#EAEDFF]"
                : "text-[#737686] hover:bg-[#EAEDFF]"
            )}
          >
            <Icon name="chat" className="text-[18px]" />
            {!collapsed && <span className="text-[13px] font-medium">Chat</span>}
          </Link>

          {/* Chat sessions (hub-scoped or global) */}
          {!collapsed && showChatSessions && (
            <div className="ml-6 border-l border-[#C3C6D7]">
              {chatSessions.length > 0 ? (
                chatSessions.map((session) => {
                  const href = hubId
                    ? `/hubs/${hubId}/chat?session=${session.id}`
                    : `/chat?session=${session.id}`;
                  return (
                    <Link
                      key={session.id}
                      href={href}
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
                  );
                })
              ) : (
                <p className="px-3 py-1 text-xs text-[#737686]">
                  No chats yet
                </p>
              )}
            </div>
          )}

          {/* Hubs Section */}
          <div className="mt-4">
            {!collapsed && (
              <div className="flex items-center gap-2 px-3 py-1 text-xs font-semibold text-[#737686] uppercase tracking-wider">
                Hubs
              </div>
            )}
            <div className={cn("space-y-1", !collapsed && "pl-3")}>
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
                      <div className={cn("flex items-center", collapsed && "justify-center")}>
                        {!collapsed && (
                          <button
                            onClick={() => toggleHub(hub.id)}
                            className="p-0.5 text-[#737686] hover:bg-[#EAEDFF] rounded transition-colors shrink-0"
                          >
                            <Icon name={isExpanded ? "expand_more" : "chevron_right"} className="text-[14px]" />
                          </button>
                        )}
                        <Link
                          href={`/hubs/${hub.id}`}
                          title={hub.name}
                          className={cn(
                            "flex flex-1 items-center gap-2 text-left text-[13px] transition-colors min-w-0",
                            collapsed ? "justify-center px-1 py-1.5" : "px-2 py-1.5",
                            isActive
                              ? "text-[#2563EB] font-medium"
                              : "text-[#737686] hover:bg-[#EAEDFF]"
                          )}
                        >
                          <Icon name="folder" className="text-[16px] shrink-0" />
                          {!collapsed && <span className="truncate">{hub.name}</span>}
                        </Link>
                      </div>
                      {!collapsed && isExpanded && hub.id === hubId && (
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
          {user?.role !== "user" && (
            <div className="mt-4">
              {!collapsed && (
                <div className="flex items-center gap-2 px-3 py-1 text-xs font-semibold text-[#737686] uppercase tracking-wider">
                  Admin
                </div>
              )}
              <div className={cn("space-y-1", !collapsed && "pl-3")}>
                <Link
                  href="/admin/users"
                  title="Users"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2"
                  )}
                >
                  <Icon name="people" className="text-[18px]" />
                  {!collapsed && <span className="text-[13px] font-medium">Users</span>}
                </Link>
              </div>
            </div>
          )}

          {/* Expand button (only when collapsed) */}
          {collapsed && (
            <button
              onClick={toggleCollapsed}
              className="mt-4 w-full flex items-center justify-center p-2 text-[#737686] hover:bg-[#EAEDFF] rounded-lg transition-colors"
              title="Expand sidebar"
            >
              <Icon name="menu" className="text-[18px]" />
            </button>
          )}
        </nav>
      </div>

      {/* Footer */}
      <div className={cn("mt-auto p-4 border-t border-[#C3C6D7]", collapsed && "px-2 py-3")}>
        <div className={cn("flex items-center gap-2", collapsed && "flex-col gap-1.5")}>
          <div className="flex h-7 w-7 items-center justify-center rounded-full bg-[#2563EB] text-xs font-bold text-white shrink-0" title={user?.full_name || user?.email || ""}>
            {user?.full_name?.charAt(0)?.toUpperCase() || user?.email?.charAt(0)?.toUpperCase() || "?"}
          </div>
          {!collapsed && (
            <div className="flex-1 truncate text-xs text-[#737686]">
              {user?.full_name || user?.email}
            </div>
          )}
          <button
            onClick={() => {
              signOut();
              router.push("/login");
            }}
            className="rounded p-1 text-[#737686] hover:bg-[#EAEDFF] transition-colors"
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
    <header className="flex h-12 shrink-0 items-center justify-between border-b border-[#C3C6D7] bg-white px-4">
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
