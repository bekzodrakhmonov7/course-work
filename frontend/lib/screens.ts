// The screens of the administration, each named once: where it is, its title, its icon and its group in the
// sidebar. The sidebar lists them from here and each screen takes its breadcrumb and heading from here; the
// administration's layout lets in system administrators only (docs/adr/0001).

/** The groups of the administration's sidebar, in their order. */
export const ADMIN_GROUPS = ["People", "Security", "Content & AI"] as const;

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
  { segment: "two-step-sign-in", title: "Two-step sign-in", icon: "key", group: "Security" },
  { segment: "security-events", title: "Security events", icon: "list_alt", group: "Security" },
  { segment: "link-lifetimes", title: "Link lifetimes", icon: "link", group: "Security" },
  { segment: "indexing", title: "Indexing", icon: "database", group: "Content & AI" },
  { segment: "providers", title: "Providers", icon: "memory", group: "Content & AI" },
  { segment: "period-of-restoring", title: "Period of restoring", icon: "restore_from_trash", group: "Content & AI" },
  { segment: "usage", title: "Usage", icon: "bar_chart", group: "Content & AI" },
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
