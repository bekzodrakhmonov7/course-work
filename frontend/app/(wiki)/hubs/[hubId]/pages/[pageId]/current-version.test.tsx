import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { HubRole, UserPublic } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser, fakeVersion, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import PageLayout from "./layout";
import PageReaderPage from "./page";
import PageEditorPage from "./edit/page";

// Viewers read the current version of a page, editors and hub administrators the newest (docs/adr/0005).
// The fake API makes a saved version current at `api.makeCurrent()`, the step of the worker the tests control.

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
});

const editor = fakeUser({ email: "editor@example.com", full_name: "Edda Editor" });

/** A hub "Docs" with the page "Tea", reading "oolong" at version 1, current; `editor` is an editor of it. */
function hubWithTea(role: HubRole): { api: FakeApi; me: UserPublic; hubId: string; pageId: string } {
  const hub = fakeHub({ name: "Docs" });
  const page = fakePage({ id: "tea", hub_id: hub.id, title: "Tea", content: "<p>oolong</p>" });
  params.hubId = hub.id;
  params.pageId = page.id;
  const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page], users: [editor] });
  api.state.members.push(fakeMembership(hub.id, user.id, role), fakeMembership(hub.id, editor.id, "editor"));
  return { api, me: user, hubId: hub.id, pageId: page.id };
}

/** `editor` does `act` with the fake API, and the session goes back to `me`. */
async function asTheEditor<T>(api: FakeApi, me: UserPublic, act: () => Promise<T>): Promise<T> {
  api.state.currentUser = editor;
  try {
    return await act();
  } finally {
    api.state.currentUser = me;
  }
}

function render(api: FakeApi, route: "read" | "edit" = "read") {
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <PageLayout>{route === "read" ? <PageReaderPage /> : <PageEditorPage />}</PageLayout>
      </HubLayout>
    </WikiProviders>,
    api
  );
}

describe("after a save", () => {
  it("a viewer reads the old text until the version is current", async () => {
    const { api, me, hubId, pageId } = hubWithTea("viewer");
    await asTheEditor(api, me, () => api.pages.update(hubId, pageId, { content: "<p>sencha</p>" }));

    render(api);
    expect(await screen.findByText("oolong")).toBeTruthy();
    expect(screen.queryByText("sencha")).toBeNull();

    cleanup();
    api.makeCurrent();
    render(api);
    expect(await screen.findByText("sencha")).toBeTruthy();
  });

  it.each<HubRole>(["editor", "admin"])(
    "a member with hub role %s reads the new text at once, with a note of the version answers come from",
    async (role) => {
      const { api, me, hubId, pageId } = hubWithTea(role);
      await asTheEditor(api, me, () => api.pages.update(hubId, pageId, { content: "<p>sencha</p>" }));

      render(api);
      expect(await screen.findByText("sencha")).toBeTruthy();
      expect(screen.getByText("The assistant still answers from version 1.")).toBeTruthy();

      cleanup();
      api.makeCurrent();
      render(api);
      await screen.findByText("sencha");
      expect(screen.queryByText(/The assistant still answers/)).toBeNull();
    }
  );

  it("shows a viewer nothing of the version answers come from", async () => {
    const { api, me, hubId, pageId } = hubWithTea("viewer");
    await asTheEditor(api, me, () => api.pages.update(hubId, pageId, { content: "<p>sencha</p>" }));

    render(api);
    await screen.findByText("oolong");
    expect(screen.queryByText(/The assistant/)).toBeNull();
    expect(screen.getByRole("button", { name: /v1/ })).toBeTruthy();
  });

  it("an editor who saves twice before indexing edits from their first save, not from the current version", async () => {
    const { api, me, hubId, pageId } = hubWithTea("editor");
    await asTheEditor(api, me, () => api.pages.update(hubId, pageId, { content: "<p>sencha</p>" }));

    render(api, "edit");

    await waitFor(() => expect(document.body.textContent).toContain("sencha"));
    expect(document.body.textContent).not.toContain("oolong");
  });
});

describe("a page with no current version", () => {
  it("is not found by a viewer until it is current", async () => {
    const { api, me, hubId } = hubWithTea("viewer");
    const created = await asTheEditor(api, me, () => api.pages.create(hubId, { title: "Matcha", content: "<p>matcha</p>" }));
    params.pageId = created.id;

    render(api);
    expect(await screen.findByText("Page not found")).toBeTruthy();

    cleanup();
    api.makeCurrent();
    render(api);
    expect(await screen.findByText("matcha")).toBeTruthy();
  });

  it("tells an editor the assistant does not answer from it yet", async () => {
    const { api, me, hubId } = hubWithTea("editor");
    const created = await asTheEditor(api, me, () => api.pages.create(hubId, { title: "Matcha", content: "<p>matcha</p>" }));
    params.pageId = created.id;

    render(api);

    expect(await screen.findByText("The assistant does not answer from this page yet.")).toBeTruthy();
  });
});

describe("the history", () => {
  it("lists to a viewer only the versions that have been current, never a skipped one", async () => {
    const { api, me, hubId, pageId } = hubWithTea("viewer");
    api.state.versions.push(fakeVersion({ page_id: pageId, version_number: 1, content: "<p>oolong</p>" }));
    await asTheEditor(api, me, async () => {
      await api.pages.update(hubId, pageId, { content: "<p>sencha</p>" });
      await api.pages.update(hubId, pageId, { content: "<p>matcha</p>" });
    });
    api.makeCurrent();

    render(api);
    fireEvent.click(await screen.findByRole("button", { name: /v3/ }));

    const listed = (await screen.findAllByRole("option")).map((option) => option.textContent);
    expect(listed.map((text) => text?.match(/^v\d+/)?.[0]).sort()).toEqual(["v1", "v3"]);
  });
});
