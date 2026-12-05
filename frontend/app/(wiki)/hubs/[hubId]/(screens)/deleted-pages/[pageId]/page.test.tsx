import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError, type AttachmentPublic, type HubRole } from "@/lib/api";
import { fakeDeletedPage, fakeHub, fakeMembership, fakePage, fakeUser } from "@/lib/api/fake";
import { formatDate } from "@/lib/utils";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../../layout";
import DeletedPageReader from "./page";

const params: { hubId?: string; pageId?: string } = {};
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/deleted-pages/${params.pageId}`,
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  push.mockClear();
  vi.useRealTimers();
});

const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });

/**
 * The hub "Docs" with "Dept" over "Budget" over "Estimate", and "Notes"; Ann, an editor, deleted "Dept" on
 * 19 November 2026 with "notes.txt" attached to it. Ten days later a member with `role` opens `opened`.
 */
function readingAs(role: HubRole, opened: "Dept" | "Budget", { archived = false } = {}) {
  vi.useFakeTimers({ toFake: ["Date"] });
  const hub = fakeHub({ name: "Docs" });
  const dept = fakePage({ hub_id: hub.id, title: "Dept", content: "<p>The department's plan</p>", created_by_id: ann.id });
  const budget = fakePage({ hub_id: hub.id, title: "Budget", parent_id: dept.id, created_by_id: ann.id });
  const estimate = fakePage({ hub_id: hub.id, title: "Estimate", parent_id: budget.id, created_by_id: ann.id });
  const notes = fakePage({ hub_id: hub.id, title: "Notes" });
  const { api, user } = signedInFakeApi({ hubs: [hub], pages: [dept, budget, estimate, notes], users: [ann] });
  api.state.members.push(fakeMembership(hub.id, user.id, role), fakeMembership(hub.id, ann.id, "editor"));
  const notesTxt: AttachmentPublic = {
    id: "notes-txt",
    page_id: dept.id,
    filename: "notes.txt",
    content_type: "text/plain",
    file_size: 5,
    created_by_id: ann.id,
    created_at: "2026-11-19T09:00:00Z",
    updated_at: "2026-11-19T09:00:00Z",
    index_status: null,
    is_image: false,
    is_searchable: true,
    version_count: 1,
    current_version_number: 1,
  };
  api.state.attachments.push(notesTxt);
  dept.attachments = [notesTxt];
  dept.content = `<p>The department's plan</p><p><a href="attachment:${notesTxt.id}">notes.txt</a></p>`;
  // Each deleted page as the server serves it to a hub administrator.
  const deletion = {
    deleted_by: { id: ann.id, email: ann.email, full_name: ann.full_name },
    deleted_at: "2026-11-19T10:00:00Z",
    restorable_until: "2026-12-19T10:00:00Z",
  };
  const estimateInTree = { id: estimate.id, title: "Estimate", may_restore: true, child_pages: [] };
  const budgetInTree = { id: budget.id, title: "Budget", may_restore: true, child_pages: [estimateInTree] };
  api.state.deletedPages = {
    [dept.id]: fakeDeletedPage({ ...deletion, pages_under: 2, child_pages: [budgetInTree] }),
    [budget.id]: fakeDeletedPage({
      ...deletion,
      pages_under: 1,
      parent_is_deleted: true,
      deleted_with: "Dept",
      child_pages: [estimateInTree],
    }),
    [estimate.id]: fakeDeletedPage({ ...deletion, parent_is_deleted: true, deleted_with: "Dept" }),
  };
  if (archived) hub.archived_at = "2026-11-20T10:00:00Z";
  vi.setSystemTime(new Date("2026-11-29T10:00:00Z"));
  params.hubId = hub.id;
  params.pageId = (opened === "Dept" ? dept : budget).id;
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <DeletedPageReader />
      </HubLayout>
    </WikiProviders>,
    api
  );
  return { api, hub, dept, budget, estimate };
}

describe("reading a deleted page", () => {
  it("shows the bar with who deleted it, when and the days left, the text, the attachments and the tree", async () => {
    const { hub, budget, estimate } = readingAs("admin", "Dept");

    const bar = await screen.findByRole("note", { name: "Deleted page" });
    expect(bar.textContent).toContain(`This page was deleted by Ann on ${formatDate("2026-11-19T10:00:00Z")}`);
    expect(bar.textContent).toContain(`20 days left, until ${formatDate("2026-12-19T10:00:00Z")}`);
    expect(within(bar).getByRole("button", { name: "Restore" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Dept" })).toBeTruthy();
    expect(screen.getByText("The department's plan")).toBeTruthy();
    expect(within(screen.getByRole("list", { name: "Attachments" })).getByText("notes.txt")).toBeTruthy();
    const tree = screen.getByRole("navigation", { name: "Pages under it" });
    expect(within(tree).getByRole("link", { name: "Budget" }).getAttribute("href")).toBe(
      `/hubs/${hub.id}/deleted-pages/${budget.id}`
    );
    expect(within(tree).getByRole("link", { name: "Estimate" }).getAttribute("href")).toBe(
      `/hubs/${hub.id}/deleted-pages/${estimate.id}`
    );
  });

  it("offers no download of a document linked in its text: the documents of a deleted page are for nobody", async () => {
    const { api } = readingAs("admin", "Dept");
    const download = vi.spyOn(api.attachments, "download");

    const link = (await screen.findByText("The department's plan")).closest(".prose-content")!.querySelector("a")!;
    await waitFor(() => expect(link.getAttribute("data-unavailable")).toBe("true"));
    fireEvent.click(link);

    expect(download).not.toHaveBeenCalled();
  });

  it("restores the page with the pages under it and lands on it", async () => {
    const { api, hub, dept } = readingAs("admin", "Dept");
    const restore = vi.spyOn(api.deletedPages, "restore");

    fireEvent.click(within(await screen.findByRole("note", { name: "Deleted page" })).getByRole("button", { name: "Restore" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("Restore “Dept” and the 2 pages under it?");
    fireEvent.click(within(dialog).getByRole("button", { name: "Restore" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}/pages/${dept.id}`));
    expect(restore).toHaveBeenCalledWith(hub.id, dept.id);
  });

  it("restores a page of the tree on its own from its own screen, at the top of the hub", async () => {
    const { api, hub, budget } = readingAs("admin", "Budget");
    const restore = vi.spyOn(api.deletedPages, "restore");

    const bar = await screen.findByRole("note", { name: "Deleted page" });
    expect(bar.textContent).toContain("This page was deleted with “Dept” by Ann");
    fireEvent.click(within(bar).getByRole("button", { name: "Restore" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("Its parent page is still deleted, so it will stand at the top of the hub.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Restore" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}/pages/${budget.id}`));
    expect(restore).toHaveBeenCalledWith(hub.id, budget.id);
  });

  it("offers no Restore in an archived hub, and says why", async () => {
    readingAs("admin", "Dept", { archived: true });

    const bar = await screen.findByRole("note", { name: "Deleted page" });
    expect(within(bar).queryByRole("button", { name: "Restore" })).toBeNull();
    expect(bar.textContent).toContain("Pages are not restored while the hub is archived.");
    expect(screen.getByText("The department's plan")).toBeTruthy();
  });

  it("says the page is not found to a member who may not restore it", async () => {
    const { api } = readingAs("editor", "Dept");
    api.refuse("deletedPages.get", new ApiError("Page not found", 404));

    expect(await screen.findByText("Page not found")).toBeTruthy();
    expect(screen.queryByRole("note", { name: "Deleted page" })).toBeNull();
  });
});
