import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { ApiError, type HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeVersion } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders, WikiSidebar } from "@/components/shell";
import { formatDate } from "@/lib/utils";
import HubLayout from "./layout";
import HubDashboardPage from "./page";
import HubSettingsPage from "./(screens)/settings/page";
import NewPagePage from "./pages/new/page";
import PageLayout from "./pages/[pageId]/layout";
import PageReaderPage from "./pages/[pageId]/page";
import PageEditorPage from "./pages/[pageId]/edit/page";

// WikiProviders and the screens read the hub and the page from the route; the guards redirect through the router.
const params: { hubId?: string; pageId?: string } = {};
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}`,
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
  delete params.hubId;
  delete params.pageId;
});

const ARCHIVED_AT = "2026-11-17T09:30:00Z";
const NOTICE = `This hub was archived on ${formatDate(ARCHIVED_AT)} and is read-only.`;

/**
 * A screen of the hub "Docs" as a member with `role` sees it, below the providers and the hub gate, as in the app.
 * The hub holds the page "Doc", which the member created, in two versions; it is archived unless `archived` says otherwise.
 */
function renderInHub(role: HubRole, screenOfTheHub: ReactNode, { archived = true }: { archived?: boolean } = {}) {
  const hub = fakeHub({ name: "Docs", archived_at: archived ? ARCHIVED_AT : null });
  const page = fakePage({ hub_id: hub.id, title: "Doc", content: "<p>second</p>", latest_version_number: 2 });
  const versions = [
    fakeVersion({ page_id: page.id, version_number: 2, content: "<p>second</p>" }),
    fakeVersion({ page_id: page.id, version_number: 1, content: "<p>original</p>", is_latest: false }),
  ];
  params.hubId = hub.id;
  params.pageId = page.id;
  const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page], versions });
  page.created_by_id = user.id;
  api.state.members.push(fakeMembership(hub.id, user.id, role));
  renderWithApi(
    <WikiProviders>
      <HubLayout>{screenOfTheHub}</HubLayout>
    </WikiProviders>,
    api
  );
  return { api, hub, page };
}

const onThePage = (route: ReactNode) => <PageLayout>{route}</PageLayout>;

describe("an archived hub", () => {
  it.each<HubRole>(["viewer", "editor", "admin"])(
    "tells a member with hub role %s that it is archived and since which date, on the hub and on a page",
    async (role) => {
      renderInHub(role, <HubDashboardPage />);
      expect((await screen.findByRole("note")).textContent).toBe(NOTICE);
      cleanup();

      renderInHub(role, onThePage(<PageReaderPage />));
      expect((await screen.findByRole("note")).textContent).toBe(NOTICE);
    }
  );

  it("shows no notice in a hub that is not archived", async () => {
    renderInHub("editor", <HubDashboardPage />, { archived: false });

    expect(await screen.findByRole("button", { name: /new page/i })).toBeTruthy();
    expect(screen.queryByRole("note")).toBeNull();
  });

  it.each<HubRole>(["editor", "admin"])("offers a member with hub role %s no new page", async (role) => {
    renderInHub(
      role,
      <>
        <WikiSidebar />
        <HubDashboardPage />
      </>
    );

    await screen.findByRole("note");
    expect(screen.getByRole("heading", { name: "Docs" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /new page/i })).toBeNull();
    expect(screen.queryByTitle("New Page")).toBeNull();
  });

  it("sends an editor who asks for a new page back to the hub instead of showing the editor", async () => {
    const { hub } = renderInHub("editor", <NewPagePage />);

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    expect(screen.queryByPlaceholderText("Page title")).toBeNull();
  });

  it.each<HubRole>(["editor", "admin"])(
    "lets a member with hub role %s read a page and its versions, without editing, deleting or restoring",
    async (role) => {
      renderInHub(role, onThePage(<PageReaderPage />));

      expect(await screen.findByRole("heading", { name: "Doc" })).toBeTruthy();
      expect(screen.getByText("second")).toBeTruthy();
      expect(screen.queryByTitle("Edit page")).toBeNull();
      expect(screen.queryByTitle("Delete page")).toBeNull();

      fireEvent.click(screen.getByRole("button", { name: /v2/ }));
      fireEvent.click(await screen.findByRole("option", { name: /v1/ }));

      expect(await screen.findByText("original")).toBeTruthy();
      expect(screen.getByText(/not the latest/)).toBeTruthy();
      expect(screen.queryByRole("button", { name: /restore/i })).toBeNull();
      expect(screen.getByRole("button", { name: "Back to latest" })).toBeTruthy();
    }
  );

  it.each<HubRole>(["editor", "admin"])("offers a member with hub role %s no Add child page and no Move", async (role) => {
    renderInHub(role, onThePage(<PageReaderPage />));

    expect(await screen.findByRole("heading", { name: "Doc" })).toBeTruthy();
    expect(screen.queryByTitle("Add child page")).toBeNull();
    expect(screen.queryByTitle("Move page")).toBeNull();
  });

  it("still offers an editor to edit, delete, move and restore in a hub that is not archived", async () => {
    renderInHub("editor", onThePage(<PageReaderPage />), { archived: false });

    expect(await screen.findByTitle("Edit page")).toBeTruthy();
    expect(screen.getByTitle("Delete page")).toBeTruthy();
    expect(screen.getByTitle("Move page")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /v2/ }));
    fireEvent.click(await screen.findByRole("option", { name: /v1/ }));
    expect(await screen.findByRole("button", { name: "Restore this version" })).toBeTruthy();
  });

  it("sends an editor who asks for the editor of a page back to the page", async () => {
    const { hub, page } = renderInHub("editor", onThePage(<PageEditorPage />));

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hub.id}/pages/${page.id}`));
    expect(screen.queryByPlaceholderText("Page title")).toBeNull();
  });

  it("keeps the members screen for a hub administrator, with the hub settings link in the hub's sidebar", async () => {
    renderInHub(
      "admin",
      <>
        <WikiSidebar />
        <HubDashboardPage />
      </>
    );
    expect(await screen.findByTitle("Hub settings")).toBeTruthy();
    cleanup();

    renderInHub("admin", <HubSettingsPage />);

    expect(await screen.findByText("me@example.com")).toBeTruthy();
    expect(screen.getByRole("button", { name: /add member/i })).toBeTruthy();
    expect(screen.getByRole("note").textContent).toBe(NOTICE);
    expect(replace).not.toHaveBeenCalled();
  });

  it("tells an editor whose editor was open when the hub was archived that the save was refused", async () => {
    const { api, hub, page } = renderInHub("editor", onThePage(<PageEditorPage />), { archived: false });
    fireEvent.change(await screen.findByPlaceholderText("Page title"), { target: { value: "Renamed" } });
    api.state.hubs.find((h) => h.id === hub.id)!.archived_at = ARCHIVED_AT;
    api.refuse("pages.update", new ApiError("Hub is read-only", 403));

    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    expect(await screen.findByText("Hub is read-only")).toBeTruthy();
    expect(api.state.pages.find((p) => p.id === page.id)!.title).toBe("Doc");
    // The editor stays open with what was typed.
    expect((screen.getByPlaceholderText("Page title") as HTMLInputElement).value).toBe("Renamed");
  });
});
