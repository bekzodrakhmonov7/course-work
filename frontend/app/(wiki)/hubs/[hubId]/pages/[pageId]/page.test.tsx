import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import PageLayout from "./layout";
import PageReaderPage from "./page";
import { formatDate } from "@/lib/utils";

const params: { hubId?: string; pageId?: string } = {};
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/pages/${params.pageId}`,
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  delete params.hubId;
  delete params.pageId;
});

const colleague = fakeUser({ email: "colleague@example.com" });

/** The page "Doc" as a member with `role` reads it; `mine` says whether they created it, or a colleague did. */
function readPage(role: HubRole, { mine }: { mine: boolean }) {
  const hub = fakeHub({ name: "Docs" });
  const page = fakePage({ hub_id: hub.id, title: "Doc" });
  params.hubId = hub.id;
  params.pageId = page.id;
  const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page], users: [colleague] });
  page.created_by_id = mine ? user.id : colleague.id;
  api.state.members.push(fakeMembership(hub.id, user.id, role), fakeMembership(hub.id, colleague.id, "editor"));
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <PageLayout>
          <PageReaderPage />
        </PageLayout>
      </HubLayout>
    </WikiProviders>,
    api
  );
}

describe("the Delete button of a page", () => {
  it("shows for the editor who created the page", async () => {
    readPage("editor", { mine: true });

    expect(await screen.findByTitle("Edit page")).toBeTruthy();
    expect(screen.getByTitle("Delete page")).toBeTruthy();
  });

  it("shows for a hub administrator on a page someone else created", async () => {
    readPage("admin", { mine: false });

    expect(await screen.findByTitle("Edit page")).toBeTruthy();
    expect(screen.getByTitle("Delete page")).toBeTruthy();
  });

  it("does not show for another editor, who still edits the page", async () => {
    readPage("editor", { mine: false });

    expect(await screen.findByTitle("Edit page")).toBeTruthy();
    expect(screen.queryByTitle("Delete page")).toBeNull();
  });

  it("does not show for a viewer, not even on a page they once created", async () => {
    readPage("viewer", { mine: true });

    expect(await screen.findByRole("heading", { name: "Doc" })).toBeTruthy();
    expect(screen.queryByTitle("Edit page")).toBeNull();
    expect(screen.queryByTitle("Delete page")).toBeNull();
  });
});

describe("deleting a page", () => {
  afterEach(() => vi.useRealTimers());

  it("names the child pages that go with it and the date until which it can be restored, then lands on the hub", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-18T10:00:00Z"));
    const hub = fakeHub({ name: "Docs" });
    const page = fakePage({ hub_id: hub.id, title: "Doc" });
    const child = fakePage({ hub_id: hub.id, title: "Child", parent_id: page.id });
    const grandchild = fakePage({ hub_id: hub.id, title: "Grandchild", parent_id: child.id });
    const beside = fakePage({ hub_id: hub.id, title: "Beside" });
    params.hubId = hub.id;
    params.pageId = page.id;
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page, child, grandchild, beside] });
    api.state.members.push(fakeMembership(hub.id, user.id, "admin"));
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <PageLayout>
            <PageReaderPage />
          </PageLayout>
        </HubLayout>
      </WikiProviders>,
      api
    );

    fireEvent.click(await screen.findByTitle("Delete page"));

    const consequence = (await screen.findByRole("note")).textContent;
    expect(consequence).toContain("2 child pages go with it");
    expect(consequence).toContain(`It can be restored until ${formatDate("2026-12-18T10:00:00Z")}`);
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    expect((await api.pages.list(hub.id)).map((p) => p.title)).toEqual(["Beside"]);
  });

  it("names the date that follows from the period of restoring a system administrator set", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-18T10:00:00Z"));
    const hub = fakeHub({ name: "Docs" });
    const page = fakePage({ hub_id: hub.id, title: "Doc" });
    params.hubId = hub.id;
    params.pageId = page.id;
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page], restorableDays: 7 });
    api.state.members.push(fakeMembership(hub.id, user.id, "admin"));
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <PageLayout>
            <PageReaderPage />
          </PageLayout>
        </HubLayout>
      </WikiProviders>,
      api
    );

    fireEvent.click(await screen.findByTitle("Delete page"));

    expect((await screen.findByRole("note")).textContent).toContain(`It can be restored until ${formatDate("2026-11-25T10:00:00Z")}`);
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    const [entry] = await api.deletedPages.list(hub.id);
    expect(entry.restorable_until).toBe("2026-11-25T10:00:00.000Z");
  });

  it("names the date that follows from the period in force when the confirmation opens, set since the page was opened", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-18T10:00:00Z"));
    const hub = fakeHub({ name: "Docs" });
    const page = fakePage({ hub_id: hub.id, title: "Doc" });
    params.hubId = hub.id;
    params.pageId = page.id;
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page] });
    api.state.members.push(fakeMembership(hub.id, user.id, "admin"));
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <PageLayout>
            <PageReaderPage />
          </PageLayout>
        </HubLayout>
      </WikiProviders>,
      api
    );
    const deleteButton = await screen.findByTitle("Delete page");

    // A system administrator shortens the period while the page is open.
    api.state.restorableDays = 3;
    fireEvent.click(deleteButton);

    const consequence = await screen.findByRole("note");
    expect(consequence.textContent).toContain(`It can be restored until ${formatDate("2026-11-21T10:00:00Z")}`);
  });
});
