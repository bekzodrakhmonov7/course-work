"use client";

import { useEffect, useMemo, useState } from "react";
import {
  useParams,
  usePathname,
  useRouter,
  useSearchParams,
} from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { useAuth } from "@/components/auth-provider";
import { AuthenticatorModal } from "@/components/authenticator-modal";
import { ChangePasswordModal } from "@/components/change-password-modal";
import { Spinner } from "@/components/ui/spinner";
import { ArchivedBadge } from "@/components/ui/archived-badge";
import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";
import {
  canEditPages,
  canSeeAdminArea,
  canSeeDeletedPages,
  canSeeGapReport,
  canSeeNeedsAttention,
  canSeeQuestionRecords,
  isArchived,
} from "@/lib/permissions";
import { pagePath, pageTree } from "@/lib/page-tree";
import { PageTree, useOpenBranches } from "@/components/page-tree";
import { useHubs } from "./hub-list-provider";
import { useHub } from "./hub-provider";
import { useChatSessions } from "./chat-sessions-provider";
import { useNeedsAttention } from "./needs-attention-provider";

/**
 * Persistent navigation column. Derives the active hub and page from the URL
 * so it needs no props from the page it sits beside.
 */
export function WikiSidebar() {
  const params = useParams<{ hubId?: string; pageId?: string }>();
  const hubId = params.hubId;
  const currentPageId = params.pageId;
  const { user, signOut } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const activeSessionId = searchParams.get("session");
  // A chat exists only inside a hub.
  const onChat = hubId ? pathname?.startsWith(`/hubs/${hubId}/chat`) : false;
  const { hubs, status: hubsStatus } = useHubs();
  const activeHub = useHub();
  const hubReady = activeHub.status === "ready" && activeHub.hubId === hubId;
  const pages = hubReady ? activeHub.pages : null;
  const tree = useMemo(() => (pages ? pageTree(pages) : []), [pages]);
  // Above the hub gate, so the state is checked here instead of through useHubPermissions().
  const showNewPage = hubReady && canEditPages(activeHub.myRole, activeHub.hub);
  const showDeletedPages = hubReady && canSeeDeletedPages(activeHub.myRole);
  const onDeletedPages = hubId
    ? pathname?.startsWith(`/hubs/${hubId}/deleted-pages`)
    : false;
  const showNeedsAttention = hubReady && canSeeNeedsAttention(activeHub.myRole);
  const onNeedsAttention = hubId
    ? pathname?.startsWith(`/hubs/${hubId}/needs-attention`)
    : false;
  const needsAttention = useNeedsAttention();
  const showGapReport = hubReady && canSeeGapReport(activeHub.myRole);
  const onGapReport = hubId
    ? pathname?.startsWith(`/hubs/${hubId}/gap-report`)
    : false;
  const showQuestionRecords =
    hubReady && canSeeQuestionRecords(activeHub.myRole);
  const onQuestionRecords = hubId
    ? pathname?.startsWith(`/hubs/${hubId}/question-records`)
    : false;
  const {
    sessions: chatSessions,
    remove: removeChatSession,
    rename: renameChatSession,
  } = useChatSessions();
  // The chat session whose title is being typed anew in its row, if any.
  const [renamingSessionId, setRenamingSessionId] = useState<string | null>(
    null,
  );
  const loading = hubsStatus === "loading" && hubs.length === 0;
  // Hubs start expanded; this holds the ones the user folded.
  const [collapsedHubs, setCollapsedHubs] = useState<Set<string>>(new Set());
  // Branches of the page tree start closed.
  const branches = useOpenBranches();
  const [collapsed, setCollapsed] = useState(false);
  const [changingPassword, setChangingPassword] = useState(false);
  const [showingAuthenticator, setShowingAuthenticator] = useState(false);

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

  function toggleHub(id: string) {
    setCollapsedHubs((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }

  // Whenever the page changes, the path to it opens. Keyed by the ids on the path, so loading the
  // hub's pages again leaves alone a branch of the path the person has closed since.
  const pathKey =
    pages && currentPageId
      ? pagePath(pages, currentPageId)
          .map((p) => p.id)
          .join("/")
      : "";
  const openBranches = branches.open;
  useEffect(() => {
    if (pathKey) openBranches(pathKey.split("/"));
  }, [currentPageId, pathKey, openBranches]);

  async function handleDeleteChatSession(
    sessionId: string,
    e: React.MouseEvent,
  ) {
    e.preventDefault();
    e.stopPropagation();
    try {
      await removeChatSession(sessionId);
      if (sessionId === activeSessionId) {
        router.replace(`/hubs/${hubId}/chat`);
      }
    } catch (err) {
      console.error("Failed to delete chat session:", err);
    }
  }

  function handleStartRenaming(sessionId: string, e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    setRenamingSessionId(sessionId);
  }

  /** An empty title, or the one the session already has, changes nothing. */
  async function handleRenameChatSession(
    sessionId: string,
    currentTitle: string | null,
    typed: string,
  ) {
    setRenamingSessionId(null);
    const title = typed.trim();
    if (!title || title === currentTitle) return;
    try {
      await renameChatSession(sessionId, title);
    } catch (err) {
      console.error("Failed to rename chat session:", err);
    }
  }

  return (
    <aside
      className={cn(
        "flex h-dvh flex-col border-r border-[#C3C6D7] bg-[#F2F3FF] overflow-y-auto transition-all duration-200",
        collapsed ? "w-14" : "w-[220px]",
      )}
    >
      <div className={cn("p-4", collapsed && "px-2 py-3")}>
        {/* Logo + collapse toggle */}
        <div
          className={cn(
            "flex items-center mb-5",
            collapsed ? "justify-center" : "justify-between",
          )}
        >
          <Link href="/dashboard" className={cn(collapsed && "hidden")}>
            <Image
              src="/logo.svg"
              alt="Course Work"
              width={40}
              height={40}
              className="object-contain"
            />
          </Link>
          {collapsed && (
            <Link
              href="/dashboard"
              className="flex items-center justify-center"
            >
              <Image
                src="/logo.svg"
                alt="Course Work"
                width={24}
                height={24}
                className="object-contain"
              />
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
            <h1 className="text-base font-bold text-[#0B1C30] mb-1">
              Wiki Directory
            </h1>
            <p className="text-[13px] text-[#737686] mb-4">
              Academic Workspace
            </p>
          </>
        )}

        {/* New Page: only inside a hub the user may edit pages in */}
        {showNewPage && (
          <button
            onClick={() => router.push(`/hubs/${hubId}/pages/new`)}
            title="New Page"
            className={cn(
              "w-full mb-5 bg-[#2563EB] text-white py-1.5 rounded-lg text-[13px] font-semibold flex items-center hover:opacity-90 transition-all",
              collapsed ? "justify-center px-2" : "justify-center gap-2 px-3",
            )}
          >
            <Icon name="add" className="text-sm" />
            {!collapsed && <span>New Page</span>}
          </button>
        )}

        <nav className="space-y-1">
          {/* Home */}
          <Link
            href="/dashboard"
            title="Home"
            className={cn(
              "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
              collapsed && "justify-center px-2",
            )}
          >
            <Icon name="home" className="text-[18px]" />
            {!collapsed && (
              <span className="text-[13px] font-medium">Home</span>
            )}
          </Link>

          {/* Chat: the active hub's, so only inside a hub */}
          {hubId && (
            <Link
              href={`/hubs/${hubId}/chat`}
              title="Chat"
              className={cn(
                "flex items-center gap-3 transition-all px-3 py-1.5 rounded-lg",
                collapsed ? "justify-center px-2" : "",
                onChat
                  ? "text-[#2563EB] font-medium bg-[#EAEDFF]"
                  : "text-[#737686] hover:bg-[#EAEDFF]",
              )}
            >
              <Icon name="chat" className="text-[18px]" />
              {!collapsed && (
                <span className="text-[13px] font-medium">Chat</span>
              )}
            </Link>
          )}

          {/* The user's chat sessions in the active hub */}
          {!collapsed && onChat && (
            <div className="ml-6 border-l border-[#C3C6D7]">
              {chatSessions.length > 0 ? (
                chatSessions.map((session) => {
                  if (session.id === renamingSessionId) {
                    return (
                      <ChatSessionTitleForm
                        key={session.id}
                        title={session.title ?? ""}
                        onSubmit={(typed) =>
                          void handleRenameChatSession(
                            session.id,
                            session.title,
                            typed,
                          )
                        }
                        onCancel={() => setRenamingSessionId(null)}
                      />
                    );
                  }
                  return (
                    <Link
                      key={session.id}
                      href={`/hubs/${hubId}/chat?session=${session.id}`}
                      className={cn(
                        "group flex items-center justify-between px-3 py-1 text-[13px] transition-all",
                        activeSessionId === session.id
                          ? "text-[#2563EB] font-bold border-l-4 border-[#2563EB] bg-[#2563EB]/10"
                          : "text-[#737686] hover:bg-[#EAEDFF]",
                      )}
                    >
                      <span className="truncate flex-1">
                        {session.title || "New chat"}
                      </span>
                      <button
                        onClick={(e) => handleStartRenaming(session.id, e)}
                        title="Rename chat"
                        aria-label={`Rename chat: ${session.title || "New chat"}`}
                        className="opacity-0 group-hover:opacity-100 focus-visible:opacity-100 p-0.5 hover:bg-[#E2E8F0] rounded transition-opacity shrink-0"
                      >
                        <Icon
                          name="edit"
                          className="text-[14px] text-[#94A3B8]"
                        />
                      </button>
                      <button
                        onClick={(e) => handleDeleteChatSession(session.id, e)}
                        title="Delete chat"
                        aria-label={`Delete chat: ${session.title || "New chat"}`}
                        className="opacity-0 group-hover:opacity-100 p-0.5 hover:bg-[#E2E8F0] rounded transition-opacity shrink-0"
                      >
                        <Icon
                          name="delete"
                          className="text-[14px] text-[#94A3B8]"
                        />
                      </button>
                    </Link>
                  );
                })
              ) : (
                <p className="px-3 py-1 text-xs text-[#737686]">No chats yet</p>
              )}
            </div>
          )}

          {/* The active hub's deleted pages: only for those who may restore them */}
          {showDeletedPages && (
            <Link
              href={`/hubs/${hubId}/deleted-pages`}
              title="Deleted pages"
              className={cn(
                "flex items-center gap-3 transition-all px-3 py-1.5 rounded-lg",
                collapsed ? "justify-center px-2" : "",
                onDeletedPages
                  ? "text-[#2563EB] font-medium bg-[#EAEDFF]"
                  : "text-[#737686] hover:bg-[#EAEDFF]",
              )}
            >
              <Icon name="restore_from_trash" className="text-[18px]" />
              {!collapsed && (
                <span className="text-[13px] font-medium">Deleted pages</span>
              )}
            </Link>
          )}

          {/* The active hub's failed versions: only for its hub administrators, with the number of them */}
          {showNeedsAttention && (
            <Link
              href={`/hubs/${hubId}/needs-attention`}
              title="Needs attention"
              className={cn(
                "flex items-center gap-3 transition-all px-3 py-1.5 rounded-lg",
                collapsed ? "justify-center px-2" : "",
                onNeedsAttention
                  ? "text-[#2563EB] font-medium bg-[#EAEDFF]"
                  : "text-[#737686] hover:bg-[#EAEDFF]",
              )}
            >
              <Icon name="report" className="text-[18px]" />
              {!collapsed && (
                <span className="text-[13px] font-medium">Needs attention</span>
              )}
              {!collapsed && needsAttention.status === "ready" && (
                <span className="ml-auto rounded-full bg-[#3E3FCC] px-2 py-0.5 text-[12px] font-semibold text-white">
                  {needsAttention.data.length}
                </span>
              )}
            </Link>
          )}

          {/* The active hub's gap report: only for its editors and hub administrators, with no number */}
          {showGapReport && (
            <Link
              href={`/hubs/${hubId}/gap-report`}
              title="Gap report"
              className={cn(
                "flex items-center gap-3 transition-all px-3 py-1.5 rounded-lg",
                collapsed ? "justify-center px-2" : "",
                onGapReport
                  ? "text-[#2563EB] font-medium bg-[#EAEDFF]"
                  : "text-[#737686] hover:bg-[#EAEDFF]",
              )}
            >
              <Icon name="help" className="text-[18px]" />
              {!collapsed && (
                <span className="text-[13px] font-medium">Gap report</span>
              )}
            </Link>
          )}

          {/* The active hub's question records: only for its hub administrators */}
          {showQuestionRecords && (
            <Link
              href={`/hubs/${hubId}/question-records`}
              title="Question records"
              className={cn(
                "flex items-center gap-3 transition-all px-3 py-1.5 rounded-lg",
                collapsed ? "justify-center px-2" : "",
                onQuestionRecords
                  ? "text-[#2563EB] font-medium bg-[#EAEDFF]"
                  : "text-[#737686] hover:bg-[#EAEDFF]",
              )}
            >
              <Icon name="forum" className="text-[18px]" />
              {!collapsed && (
                <span className="text-[13px] font-medium">
                  Question records
                </span>
              )}
            </Link>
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
                  const isExpanded = !collapsedHubs.has(hub.id);
                  const isActive = hub.id === hubId;
                  return (
                    <div key={hub.id}>
                      <div
                        className={cn(
                          "flex items-center",
                          collapsed && "justify-center",
                        )}
                      >
                        {!collapsed && (
                          <button
                            onClick={() => toggleHub(hub.id)}
                            className="p-0.5 text-[#737686] hover:bg-[#EAEDFF] rounded transition-colors shrink-0"
                          >
                            <Icon
                              name={
                                isExpanded ? "expand_more" : "chevron_right"
                              }
                              className="text-[14px]"
                            />
                          </button>
                        )}
                        <Link
                          href={`/hubs/${hub.id}`}
                          // The collapsed sidebar shows only the icon, so the title says it too.
                          title={
                            isArchived(hub)
                              ? `${hub.name} (archived)`
                              : hub.name
                          }
                          className={cn(
                            "flex flex-1 items-center gap-2 text-left text-[13px] transition-colors min-w-0",
                            collapsed
                              ? "justify-center px-1 py-1.5"
                              : "px-2 py-1.5",
                            isActive
                              ? "text-[#2563EB] font-medium"
                              : "text-[#737686] hover:bg-[#EAEDFF]",
                          )}
                        >
                          <Icon
                            name="folder"
                            className="text-[16px] shrink-0"
                          />
                          {!collapsed && (
                            <span className="truncate">{hub.name}</span>
                          )}
                          {!collapsed && isArchived(hub) && (
                            <ArchivedBadge className="ml-auto shrink-0" />
                          )}
                        </Link>
                      </div>
                      {!collapsed && isExpanded && hub.id === hubId && (
                        <div className="ml-6 border-l border-[#C3C6D7]">
                          {tree.length > 0 ? (
                            <PageTree
                              nodes={tree}
                              isOpen={branches.isOpen}
                              onToggle={branches.toggle}
                              renderPage={(page) => (
                                <Link
                                  href={`/hubs/${hub.id}/pages/${page.id}`}
                                  title={page.title}
                                  aria-current={
                                    page.id === currentPageId
                                      ? "page"
                                      : undefined
                                  }
                                  // DESIGN.md's px-3 would leave a deep title too little of the 220px
                                  // sidebar beside the toggle and the indentation, so the row keeps px-1.5.
                                  className={cn(
                                    "flex items-center px-1.5 py-1.5 text-[13px] transition-all",
                                    page.id === currentPageId
                                      ? "text-[#2563EB] font-bold border-l-4 border-[#2563EB] bg-[#2563EB]/10"
                                      : "text-[#737686] hover:bg-[#EAEDFF] rounded-md",
                                  )}
                                >
                                  <span className="truncate">{page.title}</span>
                                </Link>
                              )}
                            />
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
          {canSeeAdminArea(user) && (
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
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="people" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">Users</span>
                  )}
                </Link>
                <Link
                  href="/admin/hubs"
                  title="Hub directory"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="hub" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">
                      Hub directory
                    </span>
                  )}
                </Link>
                <Link
                  href="/admin/two-step-sign-in"
                  title="Two-step sign-in"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="security" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">
                      Two-step sign-in
                    </span>
                  )}
                </Link>
                <Link
                  href="/admin/period-of-restoring"
                  title="Period of restoring"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="restore_from_trash" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">
                      Period of restoring
                    </span>
                  )}
                </Link>
                <Link
                  href="/admin/link-lifetimes"
                  title="Link lifetimes"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="schedule" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">
                      Link lifetimes
                    </span>
                  )}
                </Link>
                <Link
                  href="/admin/indexing"
                  title="Indexing"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="manage_search" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">Indexing</span>
                  )}
                </Link>
                <Link
                  href="/admin/providers"
                  title="Providers"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="dns" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">Providers</span>
                  )}
                </Link>
                <Link
                  href="/admin/security-events"
                  title="Security events"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="policy" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">
                      Security events
                    </span>
                  )}
                </Link>
                <Link
                  href="/admin/usage"
                  title="Usage"
                  className={cn(
                    "flex items-center gap-3 text-[#737686] hover:bg-[#EAEDFF] transition-all px-3 py-1.5 rounded-lg",
                    collapsed && "justify-center px-2",
                  )}
                >
                  <Icon name="monitoring" className="text-[18px]" />
                  {!collapsed && (
                    <span className="text-[13px] font-medium">Usage</span>
                  )}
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
      <div
        className={cn(
          "mt-auto p-4 border-t border-[#C3C6D7]",
          collapsed && "px-2 py-3",
        )}
      >
        <div
          className={cn(
            "flex items-center gap-2",
            collapsed && "flex-col gap-1.5",
          )}
        >
          <div
            className="flex h-7 w-7 items-center justify-center rounded-full bg-[#2563EB] text-xs font-bold text-white shrink-0"
            title={user?.full_name || user?.email || ""}
          >
            {user?.full_name?.charAt(0)?.toUpperCase() ||
              user?.email?.charAt(0)?.toUpperCase() ||
              "?"}
          </div>
          {!collapsed && (
            <div className="flex-1 truncate text-xs text-[#737686]">
              {user?.full_name || user?.email}
            </div>
          )}
          <button
            onClick={() => setChangingPassword(true)}
            className="rounded p-1 text-[#737686] hover:bg-[#EAEDFF] transition-colors"
            title="Change password"
          >
            <Icon name="key" className="text-sm" />
          </button>
          <button
            onClick={() => setShowingAuthenticator(true)}
            className="rounded p-1 text-[#737686] hover:bg-[#EAEDFF] transition-colors"
            title="Two-step sign-in"
          >
            <Icon name="phonelink_lock" className="text-sm" />
          </button>
          <button
            onClick={() => {
              signOut().then(
                () => router.push("/login"),
                () =>
                  window.alert(
                    "Could not sign out. Check the connection and try again.",
                  ),
              );
            }}
            className="rounded p-1 text-[#737686] hover:bg-[#EAEDFF] transition-colors"
            title="Sign out"
          >
            <Icon name="logout" className="text-sm" />
          </button>
        </div>
      </div>
      {changingPassword && (
        <ChangePasswordModal onClose={() => setChangingPassword(false)} />
      )}
      {showingAuthenticator && (
        <AuthenticatorModal onClose={() => setShowingAuthenticator(false)} />
      )}
    </aside>
  );
}

/** A chat session's row while it is renamed: Enter keeps the title typed; Escape or leaving the field gives up. */
function ChatSessionTitleForm({
  title,
  onSubmit,
  onCancel,
}: {
  title: string;
  onSubmit: (typed: string) => void;
  onCancel: () => void;
}) {
  const [typed, setTyped] = useState(title);
  return (
    <form
      className="px-2 py-0.5"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(typed);
      }}
    >
      <input
        autoFocus
        aria-label="Chat session title"
        value={typed}
        maxLength={255}
        onChange={(e) => setTyped(e.target.value)}
        onFocus={(e) => e.target.select()}
        onKeyDown={(e) => {
          if (e.key === "Escape") onCancel();
        }}
        onBlur={onCancel}
        className="w-full rounded-lg border border-[#C3C6D7] bg-white px-1 py-0.5 text-[13px] text-[#0B1C30] outline-none focus:border-transparent focus:ring-2 focus:ring-[#2563EB]"
      />
    </form>
  );
}
