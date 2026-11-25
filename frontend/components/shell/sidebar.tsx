"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { useAuth } from "@/components/auth-provider";
import { AuthenticatorModal } from "@/components/authenticator-modal";
import { ChangePasswordModal } from "@/components/change-password-modal";
import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";
import {
  canEditPages,
  canManageHub,
  canSeeAdminArea,
  canSeeDeletedPages,
  canSeeGapReport,
  canSeeNeedsAttention,
  canSeeQuestionRecords,
} from "@/lib/permissions";
import { pagePath, pageTree } from "@/lib/page-tree";
import { PageTree, useOpenBranches } from "@/components/page-tree";
import { useHubs } from "./hub-list-provider";
import { useHub } from "./hub-provider";
import { useChatSessions } from "./chat-sessions-provider";
import { useNeedsAttention } from "./needs-attention-provider";
import { HubSwitcher, type Space } from "./hub-switcher";

/** Where "Back to …" in the administration leads: the last place outside it, kept for the browser tab. */
const RETURN_KEY = "wiki_return_to";

/** The screens of the administration, in the groups the sidebar shows them in. */
const ADMIN_GROUPS: { label: string; links: { href: string; title: string; icon: string }[] }[] = [
  {
    label: "People",
    links: [
      { href: "/admin/users", title: "Users", icon: "group" },
      { href: "/admin/hubs", title: "Hub directory", icon: "grid_view" },
    ],
  },
  {
    label: "Security",
    links: [
      { href: "/admin/two-step-sign-in", title: "Two-step sign-in", icon: "key" },
      { href: "/admin/security-events", title: "Security events", icon: "list_alt" },
      { href: "/admin/link-lifetimes", title: "Link lifetimes", icon: "link" },
    ],
  },
  {
    label: "Content & AI",
    links: [
      { href: "/admin/indexing", title: "Indexing", icon: "database" },
      { href: "/admin/providers", title: "Providers", icon: "memory" },
      { href: "/admin/period-of-restoring", title: "Period of restoring", icon: "restore_from_trash" },
      { href: "/admin/usage", title: "Usage", icon: "bar_chart" },
    ],
  },
];

/** Is the person typing, so that a letter key is text and not a shortcut? */
function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/**
 * Persistent navigation column. Derives the space (all hubs, a hub, the administration), the active hub and page
 * from the URL, so it needs no props from the page it sits beside. It shows only the space one is in; the switcher
 * at its top leads to the others.
 */
export function WikiSidebar() {
  const params = useParams<{ hubId?: string; pageId?: string }>();
  const hubId = params.hubId;
  const currentPageId = params.pageId;
  const { user, signOut } = useAuth();
  const router = useRouter();
  const pathname = usePathname() ?? "";
  const searchParams = useSearchParams();
  const activeSessionId = searchParams.get("session");
  const onAdmin = pathname.startsWith("/admin");
  const isSystemAdministrator = canSeeAdminArea(user);
  const { hubs, status: hubsStatus } = useHubs();
  const activeHub = useHub();
  const hubReady = activeHub.status === "ready" && activeHub.hubId === hubId;
  const pages = hubReady ? activeHub.pages : null;
  const tree = useMemo(() => (pages ? pageTree(pages) : []), [pages]);
  const myRole = hubReady ? activeHub.myRole : null;
  const hubName = hubReady ? activeHub.hub.name : (hubs.find((h) => h.id === hubId)?.name ?? null);
  const space: Space = onAdmin ? { kind: "admin" } : hubId ? { kind: "hub", name: hubName } : { kind: "home" };
  const on = (suffix: string) => (hubId ? pathname.startsWith(`/hubs/${hubId}${suffix}`) : false);
  const onChat = on("/chat");
  const needsAttention = useNeedsAttention();
  const {
    sessions: chatSessions,
    remove: removeChatSession,
    rename: renameChatSession,
  } = useChatSessions();
  // The chat session whose title is being typed anew in its row, if any.
  const [renamingSessionId, setRenamingSessionId] = useState<string | null>(null);
  const loadingHubs = hubsStatus === "loading" && hubs.length === 0;
  // Branches of the page tree start closed.
  const branches = useOpenBranches();
  const [collapsed, setCollapsed] = useState(false);
  const [changingPassword, setChangingPassword] = useState(false);
  const [showingAuthenticator, setShowingAuthenticator] = useState(false);
  const [returnTo, setReturnTo] = useState<{ href: string; label: string } | null>(null);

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

  // Outside the administration, remember where one is; inside it, read where one came from.
  const currentPageTitle = currentPageId ? pages?.find((p) => p.id === currentPageId)?.title : undefined;
  const search = searchParams.toString();
  useEffect(() => {
    if (onAdmin) {
      try {
        const saved = sessionStorage.getItem(RETURN_KEY);
        setReturnTo(saved ? JSON.parse(saved) : null);
      } catch {
        setReturnTo(null);
      }
      return;
    }
    const label = currentPageTitle ?? (onChat ? "Chat" : null) ?? hubName ?? "All hubs";
    sessionStorage.setItem(RETURN_KEY, JSON.stringify({ href: pathname + (search ? `?${search}` : ""), label }));
  }, [onAdmin, pathname, search, currentPageTitle, onChat, hubName]);

  // G then A opens the administration from anywhere, for a system administrator.
  useEffect(() => {
    if (!isSystemAdministrator) return;
    let armedAt = 0;
    function onKey(e: KeyboardEvent) {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target)) return;
      const key = e.key.toLowerCase();
      if (key === "g") armedAt = Date.now();
      else if (key === "a" && Date.now() - armedAt < 1000) {
        armedAt = 0;
        router.push("/admin/users");
      } else armedAt = 0;
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [isSystemAdministrator, router]);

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

  async function handleDeleteChatSession(sessionId: string, e: React.MouseEvent) {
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
  async function handleRenameChatSession(sessionId: string, currentTitle: string | null, typed: string) {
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
        "flex h-dvh shrink-0 flex-col border-r border-line bg-surface-subtle transition-[width] duration-150",
        collapsed ? "w-14" : "w-60"
      )}
    >
      <div className={cn("flex flex-col gap-3 px-3 pt-3", collapsed && "px-2")}>
        {/* Logo + collapse toggle */}
        <div className={cn("flex h-8 items-center", collapsed ? "justify-center" : "justify-between pl-1")}>
          <Link href="/dashboard" className="flex items-center gap-2 text-sm font-semibold text-fg">
            <Image src="/logo.svg" alt="Wiki" width={20} height={20} className="object-contain" />
            {!collapsed && <span>Wiki</span>}
          </Link>
          {!collapsed && (
            <button
              onClick={toggleCollapsed}
              className="flex h-7 w-7 items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-surface-muted hover:text-fg"
              title="Collapse sidebar"
            >
              <Icon name="left_panel_close" className="text-[18px]" />
            </button>
          )}
        </div>

        <HubSwitcher
          space={space}
          hubs={hubs}
          loading={loadingHubs}
          activeHubId={hubId}
          showAdministration={isSystemAdministrator}
          collapsed={collapsed}
        />
      </div>

      <nav className={cn("mt-3 flex flex-1 flex-col gap-0.5 overflow-y-auto px-3 pb-3", collapsed && "px-2")}>
        {space.kind === "home" && (
          <NavLink href="/dashboard" title="Hubs" icon="grid_view" active={pathname.startsWith("/dashboard")} collapsed={collapsed}>
            Hubs
          </NavLink>
        )}

        {space.kind === "admin" && (
          <>
            {!collapsed && (
              <Link
                href={returnTo?.href ?? "/dashboard"}
                className="mb-1 flex h-7 items-center gap-1.5 rounded-md px-2 text-sm text-fg-muted transition-colors hover:bg-surface-muted hover:text-fg"
              >
                <Icon name="chevron_left" className="text-[16px]" />
                <span className="truncate">Back to {returnTo?.label ?? "All hubs"}</span>
              </Link>
            )}
            {ADMIN_GROUPS.map((group) => (
              <div key={group.label} className="flex flex-col gap-0.5">
                {!collapsed && <GroupLabel>{group.label}</GroupLabel>}
                {group.links.map((link) => (
                  <NavLink
                    key={link.href}
                    href={link.href}
                    title={link.title}
                    icon={link.icon}
                    active={pathname.startsWith(link.href)}
                    collapsed={collapsed}
                  >
                    {link.title}
                  </NavLink>
                ))}
              </div>
            ))}
          </>
        )}

        {space.kind === "hub" && hubId && (
          <>
            <NavLink href={`/hubs/${hubId}/chat`} title="Chat" icon="chat_bubble" active={onChat} collapsed={collapsed}>
              Chat
            </NavLink>

            {/* The user's chat sessions in the active hub */}
            {!collapsed && onChat && (
              <div className="mb-1 ml-4 border-l border-line pl-2">
                {chatSessions.length > 0 ? (
                  chatSessions.map((session) => {
                    if (session.id === renamingSessionId) {
                      return (
                        <ChatSessionTitleForm
                          key={session.id}
                          title={session.title ?? ""}
                          onSubmit={(typed) => void handleRenameChatSession(session.id, session.title, typed)}
                          onCancel={() => setRenamingSessionId(null)}
                        />
                      );
                    }
                    const active = activeSessionId === session.id;
                    return (
                      <Link
                        key={session.id}
                        href={`/hubs/${hubId}/chat?session=${session.id}`}
                        className={cn(
                          "group flex h-7 items-center gap-1 rounded-md px-2 text-sm transition-colors",
                          active ? "bg-white font-medium text-fg ring-1 ring-line" : "text-fg-muted hover:bg-surface-muted hover:text-fg"
                        )}
                      >
                        <span className="flex-1 truncate">{session.title || "New chat"}</span>
                        <button
                          onClick={(e) => handleStartRenaming(session.id, e)}
                          title="Rename chat"
                          aria-label={`Rename chat: ${session.title || "New chat"}`}
                          className="shrink-0 rounded-sm p-0.5 text-fg-subtle opacity-0 transition-opacity hover:text-fg group-hover:opacity-100 focus-visible:opacity-100"
                        >
                          <Icon name="edit" className="text-[14px]" />
                        </button>
                        <button
                          onClick={(e) => handleDeleteChatSession(session.id, e)}
                          title="Delete chat"
                          aria-label={`Delete chat: ${session.title || "New chat"}`}
                          className="shrink-0 rounded-sm p-0.5 text-fg-subtle opacity-0 transition-opacity hover:text-danger group-hover:opacity-100 focus-visible:opacity-100"
                        >
                          <Icon name="delete" className="text-[14px]" />
                        </button>
                      </Link>
                    );
                  })
                ) : (
                  <p className="px-2 py-1 text-xs text-fg-subtle">No chats yet</p>
                )}
              </div>
            )}

            {/* New Page: only inside a hub the user may edit pages in */}
            {hubReady && canEditPages(activeHub.myRole, activeHub.hub) && (
              <button
                onClick={() => router.push(`/hubs/${hubId}/pages/new`)}
                title="New Page"
                className={cn(navRow(false), collapsed && "justify-center px-0")}
              >
                <Icon name="add" className="text-[18px]" />
                {!collapsed && <span>New page</span>}
              </button>
            )}

            {myRole && canSeeNeedsAttention(myRole) && (
              <NavLink
                href={`/hubs/${hubId}/needs-attention`}
                title="Needs attention"
                icon="flag"
                active={on("/needs-attention")}
                collapsed={collapsed}
                trailing={
                  needsAttention.status === "ready" && needsAttention.data.length > 0 ? (
                    <span className="ml-auto min-w-[18px] rounded-full bg-surface-muted px-1.5 text-center text-[11px] font-medium leading-[18px] text-fg-muted">
                      {needsAttention.data.length}
                    </span>
                  ) : undefined
                }
              >
                Needs attention
              </NavLink>
            )}
            {myRole && canSeeGapReport(myRole) && (
              <NavLink href={`/hubs/${hubId}/gap-report`} title="Gap report" icon="help" active={on("/gap-report")} collapsed={collapsed}>
                Gap report
              </NavLink>
            )}
            {myRole && canSeeQuestionRecords(myRole) && (
              <NavLink
                href={`/hubs/${hubId}/question-records`}
                title="Question records"
                icon="forum"
                active={on("/question-records")}
                collapsed={collapsed}
              >
                Question records
              </NavLink>
            )}
            {myRole && canSeeDeletedPages(myRole) && (
              <NavLink
                href={`/hubs/${hubId}/deleted-pages`}
                title="Deleted pages"
                icon="restore_from_trash"
                active={on("/deleted-pages")}
                collapsed={collapsed}
              >
                Deleted pages
              </NavLink>
            )}
            {myRole && canManageHub(myRole) && (
              <NavLink href={`/hubs/${hubId}/settings`} title="Hub settings" icon="settings" active={on("/settings")} collapsed={collapsed}>
                Hub settings
              </NavLink>
            )}

            {/* The hub's pages */}
            {!collapsed && hubReady && (
              <>
                <GroupLabel>Pages</GroupLabel>
                {tree.length > 0 ? (
                  <PageTree
                    nodes={tree}
                    isOpen={branches.isOpen}
                    onToggle={branches.toggle}
                    renderPage={(page) => {
                      const current = page.id === currentPageId;
                      return (
                        <Link
                          href={`/hubs/${hubId}/pages/${page.id}`}
                          title={page.title}
                          aria-current={current ? "page" : undefined}
                          className={cn(
                            "flex h-7 items-center rounded-md px-1.5 text-sm transition-colors",
                            current ? "bg-white font-medium text-fg ring-1 ring-line" : "text-fg-muted hover:bg-surface-muted hover:text-fg"
                          )}
                        >
                          <span className="truncate">{page.title}</span>
                        </Link>
                      );
                    }}
                  />
                ) : (
                  <p className="px-2 py-1 text-xs text-fg-subtle">No pages yet</p>
                )}
              </>
            )}
          </>
        )}

        {collapsed && (
          <button
            onClick={toggleCollapsed}
            className="mt-2 flex h-8 w-full items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-surface-muted hover:text-fg"
            title="Expand sidebar"
          >
            <Icon name="left_panel_open" className="text-[18px]" />
          </button>
        )}
      </nav>

      {/* Footer: the administration for a system administrator, then the account */}
      <div className={cn("flex flex-col gap-0.5 border-t border-line p-3", collapsed && "items-center px-2")}>
        {isSystemAdministrator && (
          <NavLink href="/admin/users" title="Administration" icon="shield" active={onAdmin} collapsed={collapsed}>
            Administration
          </NavLink>
        )}
        <div className={cn("flex items-center gap-2 px-1 pt-1", collapsed && "flex-col gap-1 px-0")}>
          <div
            className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line bg-white text-[11px] font-semibold text-fg-muted"
            title={user?.full_name || user?.email || ""}
          >
            {user?.full_name?.charAt(0)?.toUpperCase() || user?.email?.charAt(0)?.toUpperCase() || "?"}
          </div>
          {!collapsed && <div className="flex-1 truncate text-sm text-fg">{user?.full_name || user?.email}</div>}
          <FooterButton title="Change password" icon="password" onClick={() => setChangingPassword(true)} />
          <FooterButton title="Two-step sign-in" icon="phonelink_lock" onClick={() => setShowingAuthenticator(true)} />
          <FooterButton
            title="Sign out"
            icon="logout"
            onClick={() => {
              signOut().then(
                () => router.push("/login"),
                () => window.alert("Could not sign out. Check the connection and try again.")
              );
            }}
          />
        </div>
      </div>
      {changingPassword && <ChangePasswordModal onClose={() => setChangingPassword(false)} />}
      {showingAuthenticator && <AuthenticatorModal onClose={() => setShowingAuthenticator(false)} />}
    </aside>
  );
}

/** The classes of one row of the sidebar's navigation. */
function navRow(active: boolean) {
  return cn(
    "flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm transition-colors",
    active ? "bg-white font-medium text-fg ring-1 ring-line" : "text-fg-muted hover:bg-surface-muted hover:text-fg"
  );
}

function NavLink({
  href,
  title,
  icon,
  active,
  collapsed,
  trailing,
  children,
}: {
  href: string;
  title: string;
  icon: string;
  active: boolean;
  collapsed: boolean;
  trailing?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      title={title}
      aria-current={active ? "page" : undefined}
      className={cn(navRow(active), collapsed && "justify-center px-0")}
    >
      <Icon name={icon} className="text-[18px]" />
      {!collapsed && <span className="truncate">{children}</span>}
      {!collapsed && trailing}
    </Link>
  );
}

function GroupLabel({ children }: { children: ReactNode }) {
  return <p className="px-2 pb-1 pt-4 text-xs text-fg-subtle">{children}</p>;
}

function FooterButton({ title, icon, onClick }: { title: string; icon: string; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      title={title}
      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-surface-muted hover:text-fg"
    >
      <Icon name={icon} className="text-[16px]" />
    </button>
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
      className="py-0.5"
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
        className="h-7 w-full rounded-md border border-line-strong bg-white px-2 text-sm text-fg outline-none focus:border-accent focus:ring-3 focus:ring-accent/15"
      />
    </form>
  );
}
