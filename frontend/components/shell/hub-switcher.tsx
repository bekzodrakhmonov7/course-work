"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";
import { isArchived } from "@/lib/permissions";
import type { HubPublic } from "@/lib/api";

/** Where the person is: the list of all hubs, inside one hub, or the administration of the whole wiki. */
export type Space = { kind: "home" } | { kind: "hub"; name: string | null } | { kind: "admin" };

/** Past this many hubs the menu offers a field to find one by name. */
const FIND_FROM = 8;

/** A hub's mark: the first letter of its name in a small grey square. */
export function HubMark({ name, className }: { name: string; className?: string }) {
  // The letter is drawn by CSS, not written as text: a control holding the mark shows only the hub's name as text,
  // so its accessible name contains the text it shows (WCAG 2.5.3).
  return (
    <span
      aria-hidden
      data-letter={name.trim().charAt(0).toUpperCase() || "?"}
      className={cn(
        "flex h-5 w-5 shrink-0 items-center justify-center rounded-sm border border-line bg-white text-[11px] font-semibold text-fg-muted before:content-[attr(data-letter)]",
        className
      )}
    />
  );
}

/** The mark of the administration space: dark, so it is never taken for a hub. */
export function AdminMark({ className }: { className?: string }) {
  return (
    <span aria-hidden className={cn("flex h-5 w-5 shrink-0 items-center justify-center rounded-sm bg-fg text-white", className)}>
      <Icon name="shield" className="text-[13px]" />
    </span>
  );
}

/**
 * The control at the top of the sidebar that names the space the person is in and, opened, leads to every other:
 * all hubs, the administration (for a system administrator) and each hub.
 */
export function HubSwitcher({
  space,
  hubs,
  loading,
  activeHubId,
  showAdministration,
  collapsed,
}: {
  space: Space;
  hubs: HubPublic[];
  loading: boolean;
  activeHubId: string | undefined;
  showAdministration: boolean;
  collapsed: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const pathname = usePathname();

  // Any move closes the menu.
  useEffect(() => setOpen(false), [pathname]);

  useEffect(() => {
    if (!open) {
      setQuery("");
      return;
    }
    function onPointer(e: PointerEvent) {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const label = space.kind === "admin" ? "Administration" : space.kind === "hub" ? space.name ?? "Hub" : "All hubs";
  const mark =
    space.kind === "admin" ? (
      <AdminMark />
    ) : space.kind === "hub" ? (
      <HubMark name={space.name ?? "?"} />
    ) : (
      <Icon name="grid_view" className="text-[18px] text-fg-muted" />
    );

  const q = query.trim().toLowerCase();
  const found = q ? hubs.filter((h) => h.name.toLowerCase().includes(q)) : hubs;
  const live = found.filter((h) => !isArchived(h));
  const archived = found.filter((h) => isArchived(h));

  const item = "flex h-8 items-center gap-2 rounded-sm px-2 text-sm text-fg transition-colors hover:bg-surface-muted";

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="true"
        aria-label={`Switch hub, now: ${label}`}
        title={label}
        className={cn(
          "flex h-8 w-full items-center gap-2 rounded-md border border-line bg-white text-sm font-medium text-fg transition-colors hover:border-line-strong",
          collapsed ? "justify-center px-0" : "px-2"
        )}
      >
        {mark}
        {!collapsed && (
          <>
            <span className="flex-1 truncate text-left">{label}</span>
            <Icon name="unfold_more" className="text-[16px] text-fg-muted" />
          </>
        )}
      </button>

      {open && (
        <div
          className={cn(
            "absolute top-full z-30 mt-1 w-64 rounded-lg border border-line bg-white p-1 shadow-overlay",
            collapsed ? "left-full -top-1 ml-2 mt-0" : "left-0"
          )}
        >
          {hubs.length >= FIND_FROM && (
            <div className="-mx-1 -mt-1 mb-1 flex items-center gap-2 border-b border-line px-3">
              <Icon name="search" className="text-[16px] text-fg-subtle" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Find a hub…"
                aria-label="Find a hub"
                className="h-9 flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-fg-subtle"
              />
            </div>
          )}
          <Link href="/dashboard" className={item}>
            <span aria-hidden className="flex w-5 shrink-0 justify-center">
              <Icon name="grid_view" className="text-[16px] text-fg-muted" />
            </span>
            All hubs
            {space.kind === "home" && <Icon name="check" className="ml-auto text-[16px] text-fg-muted" />}
          </Link>
          {showAdministration && (
            <Link href="/admin/users" className={item}>
              <AdminMark />
              Administration
              {space.kind === "admin" && <Icon name="check" className="ml-auto text-[16px] text-fg-muted" />}
            </Link>
          )}
          <div className="-mx-1 my-1 border-t border-line" />
          <div className="max-h-72 overflow-y-auto">
            {loading ? (
              <div className="flex justify-center py-3">
                <Spinner className="h-4 w-4" />
              </div>
            ) : found.length === 0 ? (
              <p className="px-2 py-1.5 text-sm text-fg-subtle">{q ? "No hub by that name" : "No hubs yet"}</p>
            ) : (
              <>
                {live.map((hub) => (
                  <HubLink key={hub.id} hub={hub} active={hub.id === activeHubId} className={item} />
                ))}
                {archived.length > 0 && (
                  <>
                    <p className="px-2 pb-0.5 pt-2 text-xs text-fg-subtle">Archived</p>
                    {archived.map((hub) => (
                      <HubLink key={hub.id} hub={hub} active={hub.id === activeHubId} className={cn(item, "text-fg-muted")} />
                    ))}
                  </>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function HubLink({ hub, active, className }: { hub: HubPublic; active: boolean; className: string }) {
  return (
    <Link
      href={`/hubs/${hub.id}`}
      title={isArchived(hub) ? `${hub.name} (archived)` : hub.name}
      aria-current={active ? "true" : undefined}
      className={cn(className, active && "bg-surface-muted")}
    >
      <HubMark name={hub.name} />
      <span className="truncate">{hub.name}</span>
      {active && <Icon name="check" className="ml-auto text-[16px] text-fg-muted" />}
    </Link>
  );
}
