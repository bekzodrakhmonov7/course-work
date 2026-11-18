import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import PageLayout from "./layout";
import PageReaderPage from "./page";

const params: { hubId?: string; pageId?: string } = {};
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/pages/${params.pageId}`,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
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
