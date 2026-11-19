import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { HubRole, IndexStatus, UserPublic } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser, fakeVersion, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import PageLayout from "./layout";
import PageReaderPage from "./page";

// Editors and hub administrators see the index status of every version; viewers see none of it (FR-08).
// The fake API makes a saved version current at `api.makeCurrent()`, the step of the worker the tests control;
// a test makes a version fail or wait on a failing model by setting its index status.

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
const PDF = "%PDF-1.4\noolong";
const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0]);

/** A hub "Docs" with the page "Tea", reading "oolong" at version 1, current; `editor` is an editor of it. */
function hubWithTea(role: HubRole): { api: FakeApi; me: UserPublic; hubId: string; pageId: string } {
  const hub = fakeHub({ name: "Docs" });
  const page = fakePage({ id: "tea", hub_id: hub.id, title: "Tea", content: "<p>oolong</p>" });
  params.hubId = hub.id;
  params.pageId = page.id;
  const { api, user } = signedInFakeApi({
    hubs: [hub],
    pages: [page],
    users: [editor],
    versions: [fakeVersion({ page_id: page.id, version_number: 1, content: "<p>oolong</p>" })],
  });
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

/** The editor saves "sencha" over "oolong": version 2, waiting for the worker. */
async function saveSencha(api: FakeApi, me: UserPublic, hubId: string, pageId: string) {
  await asTheEditor(api, me, () => api.pages.update(hubId, pageId, { content: "<p>sencha</p>" }));
  return api.state.versions.find((v) => v.version_number === 2)!;
}

/** The newest version's status, changed as the worker would leave it. */
function workerLeaves(version: { index_status?: IndexStatus | null }, change: Partial<IndexStatus>) {
  version.index_status = { ...version.index_status!, ...change };
}

function render(api: FakeApi) {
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

/** What the page's header says of the newest version's index status; null while it says nothing. */
const header = () => screen.queryByRole("status", { name: "Index status of the newest version" });
const inHeader = () => within(header()!);

describe("the page's header", () => {
  it.each<HubRole>(["editor", "admin"])(
    "shows a member with hub role %s the status of the newest version while it is not current, and nothing once it is",
    async (role) => {
      const { api, me, hubId, pageId } = hubWithTea(role);
      await saveSencha(api, me, hubId, pageId);

      render(api);
      await screen.findByText("sencha");
      expect(inHeader().getByText("queued")).toBeTruthy();

      cleanup();
      api.makeCurrent();
      render(api);
      await screen.findByText("sencha");
      expect(header()).toBeNull();
    }
  );

  it("shows a delayed version with the time of the save, and that the wiki keeps trying", async () => {
    const { api, me, hubId, pageId } = hubWithTea("editor");
    const saved = await saveSencha(api, me, hubId, pageId);
    workerLeaves(saved, { delayed: true, next_attempt_at: new Date(Date.now() + 60_000).toISOString() });

    render(api);

    await screen.findByText("sencha");
    const delayed = inHeader().getByText(/Delayed: the wiki keeps trying\./);
    expect(delayed.querySelector("time")?.getAttribute("datetime")).toBe(saved.index_status!.saved_at);
    expect(inHeader().getByText("queued")).toBeTruthy();
  });

  it("shows a failure's reason with Try again, which queues the version again", async () => {
    const { api, me, hubId, pageId } = hubWithTea("editor");
    const saved = await saveSencha(api, me, hubId, pageId);
    workerLeaves(saved, { state: "failed", reason: "The text of this version could not be read." });

    render(api);
    expect(await screen.findByText("The text of this version could not be read.")).toBeTruthy();
    fireEvent.click(inHeader().getByRole("button", { name: "Try again" }));

    await waitFor(() => expect(inHeader().getByText("queued")).toBeTruthy());
    expect(screen.queryByText("The text of this version could not be read.")).toBeNull();
    expect(saved.index_status?.state).toBe("queued");
  });
});

describe("the attachment list", () => {
  it("shows an editor the status of each attachment, and Try again beside a failed one", async () => {
    const { api, me, hubId, pageId } = hubWithTea("editor");
    const [report] = await asTheEditor(api, me, () =>
      Promise.all([
        api.attachments.upload(hubId, pageId, new File([PDF], "report.pdf")),
        api.attachments.upload(hubId, pageId, new File([PNG], "chart.png")),
      ])
    );
    workerLeaves(api.state.attachmentVersions[report.id][0], { state: "failed", reason: "The file could not be read." });

    render(api);
    const list = await screen.findByRole("list", { name: "Attachments" });
    const row = (name: string) => within(list).getByText(name).closest("li")!;
    expect(within(row("chart.png")).getByText("not searchable")).toBeTruthy();
    expect(within(row("report.pdf")).getByText("failed")).toBeTruthy();
    expect(within(row("report.pdf")).getByText("The file could not be read.")).toBeTruthy();

    fireEvent.click(within(row("report.pdf")).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(within(row("report.pdf")).getByText("queued")).toBeTruthy());

    // Opened, each version shows its own.
    fireEvent.click(within(row("report.pdf")).getByRole("button", { name: "report.pdf" }));
    const versions = await screen.findByRole("list", { name: "Versions of report.pdf" });
    expect(within(versions).getByText("queued")).toBeTruthy();
  });
});

describe("the history", () => {
  it("shows an editor the status beside every version", async () => {
    const { api, me, hubId, pageId } = hubWithTea("editor");
    await saveSencha(api, me, hubId, pageId);
    await asTheEditor(api, me, () => api.pages.update(hubId, pageId, { content: "<p>matcha</p>" }));
    api.makeCurrent();

    render(api);
    fireEvent.click(await screen.findByRole("button", { name: /v3/ }));

    const options = await screen.findAllByRole("option");
    const states = Object.fromEntries(
      options.map((option) => [
        option.textContent?.match(/^v\d+/)?.[0],
        within(option).queryByTestId("index-status")?.textContent ?? null,
      ])
    );
    // The first version was there before the fake knew of index status.
    expect(states).toEqual({ v3: "done", v2: "skipped", v1: null });
  });
});

describe("a viewer", () => {
  it("is shown no index status in the header, the attachment list or the history", async () => {
    const { api, me, hubId, pageId } = hubWithTea("viewer");
    await asTheEditor(api, me, async () => {
      await api.attachments.upload(hubId, pageId, new File([PDF], "report.pdf"));
      await api.attachments.upload(hubId, pageId, new File([PNG], "chart.png"));
    });
    api.makeCurrent();
    const saved = await saveSencha(api, me, hubId, pageId);
    workerLeaves(saved, { state: "failed", reason: "The text of this version could not be read." });
    await asTheEditor(api, me, () => api.attachments.upload(hubId, pageId, new File([PDF + "|sencha"], "report.pdf")));

    render(api);
    await screen.findByRole("list", { name: "Attachments" });
    fireEvent.click(screen.getByRole("button", { name: /v1/ }));
    fireEvent.click(screen.getByRole("button", { name: "report.pdf" }));
    await screen.findByRole("list", { name: "Versions of report.pdf" });

    expect(screen.queryAllByTestId("index-status")).toEqual([]);
    expect(header()).toBeNull();
    expect(screen.queryByText(/could not be read|keeps trying/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });
});
