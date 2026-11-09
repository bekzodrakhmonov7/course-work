import { afterEach, describe, expect, it, vi } from "vitest";
import { parseApiDate, timeAgo } from "./utils";

afterEach(() => vi.useRealTimers());

describe("parseApiDate", () => {
  it("reads a timestamp without an offset as UTC, not as local time", () => {
    expect(parseApiDate("2026-11-09T20:30:15").toISOString()).toBe("2026-11-09T20:30:15.000Z");
    expect(parseApiDate("2026-11-09T20:30:15.123456").toISOString()).toBe("2026-11-09T20:30:15.123Z");
  });

  it("keeps an explicit offset or Z as given", () => {
    expect(parseApiDate("2026-11-09T20:30:15Z").toISOString()).toBe("2026-11-09T20:30:15.000Z");
    expect(parseApiDate("2026-11-09T22:30:15+02:00").toISOString()).toBe("2026-11-09T20:30:15.000Z");
    expect(parseApiDate("2026-11-09T18:30:15-0200").toISOString()).toBe("2026-11-09T20:30:15.000Z");
  });
});

describe("timeAgo", () => {
  it("says 'just now' for a page saved seconds ago, whatever the browser's timezone", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-09T20:30:45Z"));
    expect(timeAgo("2026-11-09T20:30:15")).toBe("just now");
    expect(timeAgo("2026-11-09T18:30:15")).toBe("2h ago");
  });
});
