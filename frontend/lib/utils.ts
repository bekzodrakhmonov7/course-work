import type { UserBrief } from "@/lib/api";

export function cn(...inputs: (string | undefined | null | false)[]): string {
  return inputs.filter(Boolean).join(" ");
}

const HAS_ZONE = /(?:Z|[+-]\d{2}:?\d{2})$/i;

/**
 * Parse a timestamp from the API. The backend's clocks are UTC; some
 * databases (SQLite) return the value without an offset, and `new Date`
 * would read that as the browser's local time. No offset means UTC here.
 */
export function parseApiDate(value: string): Date {
  return new Date(HAS_ZONE.test(value) ? value : `${value}Z`);
}

export function timeAgo(dateStr: string): string {
  const now = Date.now();
  const date = parseApiDate(dateStr).getTime();
  const diff = now - date;
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return parseApiDate(dateStr).toLocaleDateString();
}

export function formatDate(iso: string): string {
  return parseApiDate(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

/** A calendar day from the API, `YYYY-MM-DD`, as a date with no time, the same day wherever the browser is. */
export function formatDay(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

export function displayName(user: { full_name: string | null; email: string } | null | undefined): string {
  return user?.full_name || user?.email || "Unknown";
}
