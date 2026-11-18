// Deleted pages, as the interface reckons them before asking the API, and how it words them. No React, no fetching.

import type { PagePublic } from "@/lib/api";
import { formatDate } from "@/lib/utils";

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

/**
 * The ids of the pages under the page, at any depth, reached through the pages `through` lets in (every page unless
 * given): with `through` letting in every page, those that go with it when it is deleted.
 */
export function pagesUnder<P extends Pick<PagePublic, "id" | "parent_id">>(
  pages: readonly P[],
  pageId: string,
  through: (page: P) => boolean = () => true
): string[] {
  const found = [pageId];
  for (let i = 0; i < found.length; i++) {
    found.push(...pages.filter((p) => p.parent_id === found[i] && !found.includes(p.id) && through(p)).map((p) => p.id));
  }
  return found.slice(1);
}

// ----- wording -----

/** "1 day", "3 days", "2 child pages". */
export function howMany(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

/** "3 days left". */
export function daysLeftSays(days: number): string {
  return `${howMany(days, "day")} left`;
}

/** The pages under a deleted page that would come back with it: "No pages under it", "2 pages under it". */
export function pagesUnderSays(count: number): string {
  return count === 0 ? "No pages under it" : `${howMany(count, "page")} under it`;
}

/** Why no deleted page offers Restore in an archived hub. */
export const NOT_RESTORED_WHILE_ARCHIVED = "Pages are not restored while the hub is archived.";

/**
 * What the confirmation of deleting a page says: the child pages that go with it, and until when it can be restored
 * under the period of restoring in force.
 */
export function deletingSays(childPages: number, restorableDays: number): string {
  const going =
    childPages === 0
      ? "No child pages go with it."
      : `${howMany(childPages, "child page")} ${childPages === 1 ? "goes" : "go"} with it.`;
  return `${going} It can be restored until ${formatDate(restorableUntil(restorableDays))}.`;
}
