// The screens of the administration and of a hub, each named once: where it is, its title, its icon and, in a hub,
// who has it. The sidebar lists them from here, each screen takes its breadcrumb and heading from here, and the
// layout above the screens lets in only those who have them (docs/adr/0001).

import type { MyHubRole } from "@/lib/api";
import {
  canManageHub,
  canSeeDeletedPages,
  canSeeGapReport,
  canSeeNeedsAttention,
  canSeeQuestionRecords,
} from "@/lib/permissions";

/** The groups of the administration's sidebar, in their order. */
export const ADMIN_GROUPS = ["People", "Security", "Content & AI", "Settings"] as const;

export interface AdminScreen {
  /** Its path below `/admin/`. */
  segment: string;
  title: string;
  icon: string;
  group: (typeof ADMIN_GROUPS)[number];
}

/** In the order of the sidebar. */
export const ADMIN_SCREENS = [
  { segment: "users", title: "Users", icon: "group", group: "People" },
  { segment: "hubs", title: "Hub directory", icon: "grid_view", group: "People" },
  { segment: "security-events", title: "Security events", icon: "list_alt", group: "Security" },
  { segment: "indexing", title: "Indexing", icon: "database", group: "Content & AI" },
  { segment: "providers", title: "Providers", icon: "memory", group: "Content & AI" },
  { segment: "usage", title: "Usage", icon: "bar_chart", group: "Content & AI" },
  // The wiki-wide settings, one screen per group of them (GLOSSARY "Wiki-wide setting").
  { segment: "two-step-sign-in", title: "Two-step sign-in", icon: "key", group: "Settings" },
  { segment: "link-lifetimes", title: "Link lifetimes", icon: "link", group: "Settings" },
  { segment: "period-of-restoring", title: "Period of restoring", icon: "restore_from_trash", group: "Settings" },
  { segment: "question-records-period", title: "Question records", icon: "history", group: "Settings" },
  { segment: "sessions", title: "Sessions", icon: "timer", group: "Settings" },
  { segment: "attachment-limits", title: "Attachment limits", icon: "attach_file", group: "Settings" },
  { segment: "indexing-settings", title: "Indexing settings", icon: "tune", group: "Settings" },
  { segment: "assistant", title: "Assistant", icon: "smart_toy", group: "Settings" },
  { segment: "usage-limits", title: "Usage limits", icon: "speed", group: "Settings" },
  { segment: "lockout", title: "Lockout", icon: "lock_clock", group: "Settings" },
  { segment: "password-rule", title: "Password rule", icon: "password", group: "Settings" },
  { segment: "request-limit", title: "Request limit", icon: "speed", group: "Settings" },
  { segment: "link-interval", title: "Link interval", icon: "schedule_send", group: "Settings" },
  { segment: "mail", title: "Mail", icon: "mail", group: "Settings" },
] as const satisfies readonly AdminScreen[];

export type AdminSegment = (typeof ADMIN_SCREENS)[number]["segment"];

export function adminScreen(segment: AdminSegment): AdminScreen {
  return ADMIN_SCREENS.find((s) => s.segment === segment)!;
}

export function adminHref(screen: Pick<AdminScreen, "segment">): string {
  return `/admin/${screen.segment}`;
}

/** Where "Administration" leads: its first screen. */
export const ADMIN_HOME = adminHref(ADMIN_SCREENS[0]);

// ---- The screens of a hub ----

export interface HubScreen {
  /** Its path below `/hubs/<hub id>/`. */
  segment: string;
  title: string;
  icon: string;
  /** Who of the hub's members has it. */
  canSee: (myRole: MyHubRole) => boolean;
}

/**
 * The screens of a hub beside its pages and its chat, in the order of the sidebar. The layout of `(screens)` lets in
 * only those `canSee` lets in; the sidebar shows them only their links.
 */
export const HUB_SCREENS = [
  { segment: "needs-attention", title: "Needs attention", icon: "flag", canSee: canSeeNeedsAttention },
  { segment: "gap-report", title: "Gap report", icon: "help", canSee: canSeeGapReport },
  { segment: "question-records", title: "Question records", icon: "forum", canSee: canSeeQuestionRecords },
  { segment: "deleted-pages", title: "Deleted pages", icon: "restore_from_trash", canSee: canSeeDeletedPages },
  { segment: "settings", title: "Hub settings", icon: "settings", canSee: canManageHub },
] as const satisfies readonly HubScreen[];

export type HubSegment = (typeof HUB_SCREENS)[number]["segment"];

/** The screen at `segment`, if it is one. */
export function hubScreen(segment: string | null): HubScreen | undefined {
  return HUB_SCREENS.find((s) => s.segment === segment);
}

export function hubHref(hubId: string, screen: Pick<HubScreen, "segment">): string {
  return `/hubs/${hubId}/${screen.segment}`;
}
