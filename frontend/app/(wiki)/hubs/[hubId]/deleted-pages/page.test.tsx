import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser } from "@/lib/api/fake";
import { formatDate } from "@/lib/utils";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../layout";
import DeletedPagesPage from "./page";

const params: { hubId?: string } = {};
const push = vi.fn();
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/deleted-pages`,
  useRouter: () => ({ push, replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  push.mockClear();
  replace.mockClear();
  vi.useRealTimers();
});

const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });

/**
 * The hub "Docs" with "Dept" over "Budget" over "Estimate", and "Notes"; Ann, an editor, deleted "Budget" on
 * 18 November 2026 and then "Dept" a day later. The screen is opened ten days after that, by a member with `role`.
 */
async function deletedPagesAs(role: HubRole, { archived = false } = {}) {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-18T10:00:00Z"));
  const hub = fakeHub({ name: "Docs" });
  const dept = fakePage({ hub_id: hub.id, title: "Dept", created_by_id: ann.id });
  const budget = fakePage({ hub_id: hub.id, title: "Budget", parent_id: dept.id, created_by_id: ann.id });
  const estimate = fakePage({ hub_id: hub.id, title: "Estimate", parent_id: budget.id, created_by_id: ann.id });
  const notes = fakePage({ hub_id: hub.id, title: "Notes" });
  params.hubId = hub.id;
  const { api, user } = signedInFakeApi({ hubs: [hub], pages: [dept, budget, estimate, notes], users: [ann] });
  api.state.members.push(fakeMembership(hub.id, user.id, role), fakeMembership(hub.id, ann.id, "editor"));
  api.state.currentUser = ann;
  await api.pages.remove(hub.id, budget.id);
  vi.setSystemTime(new Date("2026-11-19T10:00:00Z"));
  await api.pages.remove(hub.id, dept.id);
  api.state.currentUser = user;
  if (archived) hub.archived_at = "2026-11-20T10:00:00Z";
  vi.setSystemTime(new Date("2026-11-29T10:00:00Z"));
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <DeletedPagesPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
  return { api, hub, dept, budget };
}

const entryOf = (title: string) => screen.getByRole("listitem", { name: title });

describe("the Deleted pages screen", () => {
  it("lists every deletion to a hub administrator with who deleted it, when, the pages under it and the days left", async () => {
    await deletedPagesAs("admin");

    await screen.findByRole("listitem", { name: "Dept" });
    expect(screen.getAllByRole("listitem").map((item) => item.getAttribute("aria-label"))).toEqual(["Dept", "Budget"]);
    const dept = entryOf("Dept").textContent;
    expect(dept).toContain(`Deleted by Ann on ${formatDate("2026-11-19T10:00:00Z")}`);
    expect(dept).toContain("No pages under it");
    expect(dept).toContain(`20 days left, until ${formatDate("2026-12-19T10:00:00Z")}`);
    const budget = entryOf("Budget").textContent;
    expect(budget).toContain("1 page under it");
    expect(budget).toContain("19 days left");
  });

  it("opens each entry's deleted page to be read", async () => {
    const { hub, dept } = await deletedPagesAs("admin");

    const link = within(await screen.findByRole("listitem", { name: "Dept" })).getByRole("link", { name: "Dept" });

    expect(link.getAttribute("href")).toBe(`/hubs/${hub.id}/deleted-pages/${dept.id}`);
  });

  it("warns that a page whose parent is still deleted will stand at the top of the hub, and lands on it once restored", async () => {
    const { api, hub, budget } = await deletedPagesAs("admin");

    fireEvent.click(within(await screen.findByRole("listitem", { name: "Budget" })).getByRole("button", { name: "Restore" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("Its parent page is still deleted, so it will stand at the top of the hub.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Restore" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}/pages/${budget.id}`));
    const pages = await api.pages.list(hub.id);
    expect(pages.map((p) => [p.title, p.parent_id])).toEqual(
      expect.arrayContaining([
        ["Budget", null],
        ["Estimate", budget.id],
      ])
    );
  });

  it("says nothing of the top of the hub for a page whose parent is there", async () => {
    await deletedPagesAs("admin");

    fireEvent.click(within(await screen.findByRole("listitem", { name: "Dept" })).getByRole("button", { name: "Restore" }));

    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).not.toContain("top of the hub");
  });

  it("offers no Restore in an archived hub, and says why", async () => {
    await deletedPagesAs("admin", { archived: true });

    await screen.findByRole("listitem", { name: "Dept" });
    expect(screen.queryByRole("button", { name: "Restore" })).toBeNull();
    expect(screen.getByText("Pages are not restored while the hub is archived.")).toBeTruthy();
  });

  it("sends a viewer back to the hub", async () => {
    const { hub } = await deletedPagesAs("viewer");

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    expect(screen.queryByRole("listitem")).toBeNull();
  });

  it("shows an editor their page that went with another's page, with the page it was deleted with, and restores it", async () => {
    const hub = fakeHub({ name: "Docs" });
    const dept = fakePage({ hub_id: hub.id, title: "Dept", created_by_id: ann.id });
    const budget = fakePage({ hub_id: hub.id, title: "Budget", parent_id: dept.id });
    params.hubId = hub.id;
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [dept, budget], users: [ann] });
    budget.created_by_id = user.id;
    api.state.members.push(fakeMembership(hub.id, user.id, "editor"), fakeMembership(hub.id, ann.id, "editor"));
    api.state.currentUser = ann;
    await api.pages.remove(hub.id, dept.id);
    api.state.currentUser = user;
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <DeletedPagesPage />
        </HubLayout>
      </WikiProviders>,
      api
    );

    const entry = await screen.findByRole("listitem", { name: "Budget" });
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(entry.textContent).toContain("Deleted with “Dept” by Ann on");
    fireEvent.click(within(entry).getByRole("button", { name: "Restore" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Restore" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}/pages/${budget.id}`));
    expect((await api.pages.list(hub.id)).map((p) => [p.title, p.parent_id])).toEqual([["Budget", null]]);
  });
});
