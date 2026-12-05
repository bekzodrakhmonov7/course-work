import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { Usage } from "@/lib/api";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import UsagePage from "./page";

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

const root = fakeUser({ email: "root@example.com", full_name: "Root", role: "admin" });
const tea = { hub_id: "tea", name: "Tea" };
const coffee = { hub_id: "coffee", name: "Coffee" };

const usage: Usage = {
  hubs: [
    { ...coffee, questions: 0, tokens_in: 0, tokens_out: 0 },
    { ...tea, questions: 3, tokens_in: 350, tokens_out: 35 },
  ],
  people: [
    {
      user_id: "ann",
      name: "Ann",
      email: "ann@example.com",
      questions: 3,
      tokens_in: 350,
      tokens_out: 35,
      per_hub: [{ ...tea, questions: 3, tokens_in: 350, tokens_out: 35 }],
    },
  ],
  today: {
    user_daily_tokens: 200000,
    hub_daily_tokens: 2000000,
    resets_at: "2026-11-23T00:00:00Z",
    hubs: [
      { id: "tea", name: "Tea", email: null, tokens: 1500000 },
      { id: "coffee", name: "Coffee", email: null, tokens: 0 },
    ],
    people: [{ id: "ann", name: "Ann", email: "ann@example.com", tokens: 190000 }],
  },
};

const noOneToday = { ...usage.today, hubs: [], people: [] };

function wiki(currentUser = root) {
  return signedInFakeApi({ currentUser, users: [root], usage }).api;
}

const rowsOf = (table: HTMLElement) => within(table).getAllByRole("row").slice(1).map((row) =>
  within(row).getAllByRole("cell").map((cell) => cell.textContent)
);

describe("UsagePage", () => {
  it("shows each hub and each person, across hubs and within each, with questions and tokens and no text column", async () => {
    renderWithApi(<UsagePage />, wiki());

    const hubs = await screen.findByRole("table", { name: "Usage per hub" });
    expect(rowsOf(hubs)).toEqual([
      ["Coffee", "0", "0", "0"],
      ["Tea", "3", "350", "35"],
    ]);
    expect(rowsOf(screen.getByRole("table", { name: "Usage per person" }))).toEqual([
      ["Ann", "ann@example.com", "All hubs", "3", "350", "35"],
      ["", "", "Tea", "3", "350", "35"],
    ]);
    expect(screen.queryByRole("columnheader", { name: /question$|answer|text/i })).toBeNull();
  });

  it("shows today's use against each hub's daily budget and each person's daily quota", async () => {
    renderWithApi(<UsagePage />, wiki());

    const hubs = await screen.findByRole("table", { name: "Today per hub" });
    expect(rowsOf(hubs)).toEqual([
      ["Tea", "1,500,000", "2,000,000", "75%"],
      ["Coffee", "0", "2,000,000", "0%"],
    ]);
    expect(rowsOf(screen.getByRole("table", { name: "Today per person" }))).toEqual([
      ["Ann", "ann@example.com", "190,000", "200,000", "95%"],
    ]);
  });

  it("says when no one asked today", async () => {
    renderWithApi(
      <UsagePage />,
      signedInFakeApi({ currentUser: root, users: [root], usage: { ...usage, today: noOneToday } }).api
    );

    expect(await screen.findByText("No one asked today.")).toBeTruthy();
  });

  it("asks for the usage of the period picked, the end day included", async () => {
    const api = wiki();
    const read = vi.spyOn(api.usage, "read");
    renderWithApi(<UsagePage />, api);
    await screen.findByRole("table", { name: "Usage per hub" });

    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-11-01" } });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-11-30" } });

    await waitFor(() =>
      expect(read).toHaveBeenLastCalledWith({
        from: new Date("2026-11-01T00:00").toISOString(),
        to: new Date("2026-12-01T00:00").toISOString(),
      })
    );
  });

  it("says when no one asked in the period", async () => {
    renderWithApi(<UsagePage />, signedInFakeApi({ currentUser: root, users: [root], usage: { hubs: [], people: [], today: noOneToday } }).api);

    expect(await screen.findByText("No questions were asked in this period.")).toBeTruthy();
  });

  it("sends anyone but a system administrator to the dashboard", async () => {
    renderWithApi(<UsagePage />, wiki(fakeUser({ email: "ann@example.com" })));

    expect(replace).toHaveBeenCalledWith("/dashboard");
  });
});
