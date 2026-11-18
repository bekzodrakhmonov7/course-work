// Deleted pages, as the interface reckons them before asking the API. No React, no fetching.

import type { PagePublic } from "@/lib/api";

/** The period of restoring until a system administrator sets another, as the backend has it. */
export const RESTORABLE_DAYS = 30;

const DAY_MS = 24 * 60 * 60 * 1000;

/** Until when a page deleted at `deletedAt` can be restored under a period of `restorableDays`, as an ISO timestamp. */
export function restorableUntil(restorableDays: number, deletedAt: Date = new Date()): string {
  return new Date(deletedAt.getTime() + restorableDays * DAY_MS).toISOString();
}

/** How many whole or started days are left until `until`; 0 once it has passed. */
export function daysLeft(until: string, now: Date = new Date()): number {
  return Math.max(0, Math.ceil((Date.parse(until) - now.getTime()) / DAY_MS));
}

/** How many of `pages` stand under the page, at any depth: those that go with it when it is deleted. */
export function countPagesUnder(pages: Pick<PagePublic, "id" | "parent_id">[], pageId: string): number {
  const under = [pageId];
  for (let i = 0; i < under.length; i++) {
    under.push(...pages.filter((p) => p.parent_id === under[i] && !under.includes(p.id)).map((p) => p.id));
  }
  return under.length - 1;
}
