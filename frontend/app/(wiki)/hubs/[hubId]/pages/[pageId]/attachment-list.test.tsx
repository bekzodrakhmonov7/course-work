import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError, type AttachmentPublic, type AttachmentVersionPublic, type HubRole, type IndexStatusPublic } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { hubAccessRequired } from "@/test/refusals";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../layout";
import PageLayout from "./layout";
import PageReaderPage from "./page";

// WikiProviders and the screens read the hub and the page from the route.
const params: { hubId?: string; pageId?: string } = {};
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}`,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  delete params.hubId;
  delete params.pageId;
});

const PAGE = "page-1";

function attachment(overrides: Partial<AttachmentPublic>): AttachmentPublic {
  return {
    id: "att-1",
    page_id: PAGE,
    filename: "file.txt",
    content_type: "text/plain",
    file_size: 1,
    created_by_id: null,
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-01T09:00:00Z",
    is_image: false,
    is_searchable: true,
    version_count: 1,
    current_version_number: 1,
    index_status: null,
    ...overrides,
  };
}

/** The index status the server serves editors and hub administrators of an attachment of a type that gives no passages. */
const notSearchable = (versionId: string, savedAt: string): IndexStatusPublic => ({
  state: "not_searchable",
  version_id: versionId,
  saved_at: savedAt,
  reason: null,
  delayed: false,
  next_attempt_at: null,
  fragments: [],
  note: null,
});

/** report.pdf in three versions, the third current, and one picture in one version, not searchable. */
const REPORT = attachment({
  id: "att-report",
  filename: "report.pdf",
  content_type: "application/pdf",
  file_size: 2048,
  version_count: 3,
  current_version_number: 3,
});
const PICTURE = attachment({
  id: "att-picture",
  filename: "diagram.png",
  content_type: "image/png",
  file_size: 512,
  is_image: true,
  is_searchable: false,
  created_at: "2026-10-30T09:00:00Z",
  index_status: notSearchable("apv1", "2026-10-30T09:00:00Z"),
});
const REPORT_VERSIONS: AttachmentVersionPublic[] = [
  { id: "av3", version_number: 3, file_size: 2048, uploaded_by_name: "Ada Editor", created_at: "2026-11-03T09:00:00Z", is_current: true, index_status: null },
  { id: "av2", version_number: 2, file_size: 1536, uploaded_by_name: "Bo Admin", created_at: "2026-11-02T09:00:00Z", is_current: false, index_status: null },
  { id: "av1", version_number: 1, file_size: 1024, uploaded_by_name: null, created_at: "2026-11-01T09:00:00Z", is_current: false, index_status: null },
];

/**
 * The reader of the page "Doc" of the hub "Docs" as a member with `role` sees it, below the providers, the hub
 * gate and the page gate, as in the app. The page holds `attachments`, report.pdf and diagram.png unless told.
 */
function renderThePage(
  role: HubRole,
  options: { attachments?: AttachmentPublic[]; archived?: boolean; content?: string } = {}
) {
  const seeded = seedThePage(role, options);
  renderSeeded(seeded.api);
  return seeded;
}

/** The hub "Docs" and its page "Doc" as `renderThePage` has them, not yet rendered. */
function seedThePage(
  role: HubRole,
  {
    attachments = [REPORT, PICTURE],
    archived = false,
    content = "<p>Body</p>",
  }: { attachments?: AttachmentPublic[]; archived?: boolean; content?: string } = {}
) {
  const hub = fakeHub({ name: "Docs", archived_at: archived ? "2026-11-17T09:30:00Z" : null });
  const page = fakePage({ id: PAGE, hub_id: hub.id, title: "Doc", content, attachments });
  params.hubId = hub.id;
  params.pageId = page.id;
  const { api, user } = signedInFakeApi({
    hubs: [hub],
    pages: [page],
    attachments,
    attachmentVersions: { [REPORT.id]: REPORT_VERSIONS },
  });
  api.state.members.push(fakeMembership(hub.id, user.id, role));
  return { api, hub, page };
}

function renderSeeded(api: FakeApi) {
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

/** The names of the files the browser is handed as downloads from now on, in order. */
function savedFiles(): string[] {
  const saved: string[] = [];
  // jsdom makes no object URLs and saves nothing; a download is a click on a link with a file name.
  Object.assign(URL, { createObjectURL: vi.fn(() => "blob:test/file"), revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push(this.download);
  });
  return saved;
}

/** The list of the page's attachments, once it has come. */
const attachmentList = () => screen.findByRole("list", { name: "Attachments" });

describe("the page's list of attachments", () => {
  it.each<HubRole>(["viewer", "editor", "admin"])(
    "shows a member with hub role %s every attachment of the page with its name and size",
    async (role) => {
      renderThePage(role);

      const entries = within(await attachmentList()).getAllByRole("listitem");
      expect(entries).toHaveLength(2);
      expect(entries[0].textContent).toContain("report.pdf");
      expect(entries[0].textContent).toContain("2.0 KB");
      expect(entries[1].textContent).toContain("diagram.png");
      expect(entries[1].textContent).toContain("512 B");
    }
  );

  it("says how many versions an attachment has when it has more than one", async () => {
    renderThePage("viewer");

    const [report, picture] = within(await attachmentList()).getAllByRole("listitem");
    expect(report.textContent).toContain("3 versions");
    expect(picture.textContent).not.toMatch(/version/i);
  });

  it("lists the versions of an opened entry, newest first, with number, uploader and time, and marks the current one", async () => {
    renderThePage("viewer");
    await attachmentList();
    expect(screen.queryByRole("list", { name: "Versions of report.pdf" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "report.pdf" }));

    const versions = within(await screen.findByRole("list", { name: "Versions of report.pdf" })).getAllByRole(
      "listitem"
    );
    expect(versions.map((v) => v.querySelector("time")?.dateTime)).toEqual(
      REPORT_VERSIONS.map((v) => v.created_at)
    );
    const [third, second, first] = versions;
    expect(third.textContent).toContain("Version 3");
    expect(third.textContent).toContain("Ada Editor");
    expect(third.textContent).toContain("Current");
    expect(second.textContent).toContain("Version 2");
    expect(second.textContent).toContain("Bo Admin");
    expect(second.textContent).not.toContain("Current");
    expect(first.textContent).toContain("Version 1");
    // The uploader is gone.
    expect(first.textContent).toContain("Unknown");
  });

  it("downloads a version through the route of one version's bytes, and the attachment through its own", async () => {
    const { api, hub } = renderThePage("viewer");
    const downloadVersion = vi.spyOn(api.attachments, "downloadVersion");
    const download = vi.spyOn(api.attachments, "download");
    const saved = savedFiles();
    await attachmentList();

    fireEvent.click(screen.getByRole("button", { name: "report.pdf" }));
    const versions = await screen.findByRole("list", { name: "Versions of report.pdf" });
    fireEvent.click(within(versions).getByRole("button", { name: "Download version 2" }));

    await waitFor(() => expect(saved).toEqual(["report (version 2).pdf"]));
    expect(downloadVersion).toHaveBeenCalledWith(hub.id, PAGE, REPORT.id, 2);
    expect(download).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Download report.pdf" }));

    await waitFor(() => expect(saved).toEqual(["report (version 2).pdf", "report.pdf"]));
    expect(download).toHaveBeenCalledWith(hub.id, PAGE, REPORT.id);
    expect(downloadVersion).toHaveBeenCalledTimes(1);
  });

  it("saves a version of a long name under the name the server gives it, shortened to 255 characters", async () => {
    // 247 characters, each one character to the server though two UTF-16 units here.
    const stem = "🍵".repeat(247);
    const long = { ...REPORT, filename: `${stem}.pdf` };
    renderThePage("viewer", { attachments: [long] });
    const saved = savedFiles();
    await attachmentList();

    fireEvent.click(screen.getByRole("button", { name: long.filename }));
    const versions = await screen.findByRole("list", { name: `Versions of ${long.filename}` });
    fireEvent.click(within(versions).getByRole("button", { name: "Download version 2" }));

    // The server keeps 255 - len(" (version 2)") - len(".pdf") = 239 characters of the stem.
    await waitFor(() => expect(saved).toEqual([`${"🍵".repeat(239)} (version 2).pdf`]));
  });

  it.each<HubRole>(["viewer", "editor"])(
    "lists and downloads attachments and their versions in an archived hub for a member with hub role %s",
    async (role) => {
      renderThePage(role, { archived: true });
      const saved = savedFiles();

      expect(within(await attachmentList()).getAllByRole("listitem")).toHaveLength(2);
      fireEvent.click(screen.getByRole("button", { name: "report.pdf" }));
      const versions = await screen.findByRole("list", { name: "Versions of report.pdf" });
      expect(within(versions).getAllByRole("listitem")).toHaveLength(3);
      fireEvent.click(within(versions).getByRole("button", { name: "Download version 1" }));
      fireEvent.click(screen.getByRole("button", { name: "Download diagram.png" }));

      await waitFor(() => expect(saved).toEqual(["report (version 1).pdf", "diagram.png"]));
    }
  );

  it.each<[HubRole, boolean]>([
    ["editor", false],
    ["admin", false],
    ["editor", true],
    ["admin", true],
  ])(
    "shows a member with hub role %s (archived hub: %s) \"not searchable\" beside an attachment of a type that gives no passages, and beside no other",
    async (role, archived) => {
      renderThePage(role, { archived });

      const [report, picture] = within(await attachmentList()).getAllByRole("listitem");
      expect(within(picture).getByText("not searchable")).toBeTruthy();
      expect(within(report).queryByText("not searchable")).toBeNull();
    }
  );

  it.each([false, true])("shows a viewer no \"not searchable\" mark (archived hub: %s)", async (archived) => {
    renderThePage("viewer", { archived });

    await attachmentList();
    expect(screen.queryByText("not searchable")).toBeNull();
  });

  it("downloads an uploaded RTF and marks it \"not searchable\"", async () => {
    const { api, hub, page } = seedThePage("editor", { attachments: [] });
    const uploaded = await api.attachments.upload(hub.id, page.id, new File(["{\\rtf1\\ansi Oolong.}"], "letter.rtf"));
    // As the server serves it: of a type that gives no passages.
    uploaded.index_status = notSearchable(api.state.attachmentVersions[uploaded.id][0].id, uploaded.created_at);
    renderSeeded(api);
    const saved = savedFiles();

    const [letter] = within(await attachmentList()).getAllByRole("listitem");
    expect(within(letter).getByText("not searchable")).toBeTruthy();
    fireEvent.click(within(letter).getByRole("button", { name: "Download letter.rtf" }));

    await waitFor(() => expect(saved).toEqual(["letter.rtf"]));
  });

  it("says plainly that a page has no attachments, without an empty list", async () => {
    renderThePage("editor", { attachments: [] });

    expect(await screen.findByText("This page has no attachments.")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Attachments" })).toBeNull();
  });

  it("shows why the list could not be had, not an empty list", async () => {
    const { api } = renderThePage("viewer");
    vi.spyOn(api.attachments, "list").mockRejectedValue(new ApiError("Service unavailable", 503));

    expect(await screen.findByText("Service unavailable")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Attachments" })).toBeNull();
    expect(screen.queryByText("This page has no attachments.")).toBeNull();
  });

  it("shows the refusal of the versions of a member removed meanwhile, not an empty list", async () => {
    const { api, hub } = renderThePage("viewer");
    await attachmentList();
    removeMe(api, hub.id);

    fireEvent.click(screen.getByRole("button", { name: "report.pdf" }));

    expect(await screen.findByText("Hub access required")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Versions of report.pdf" })).toBeNull();
  });

  it("shows the refusal of a download of a member removed meanwhile, of a version and of the attachment", async () => {
    const { api, hub } = renderThePage("viewer");
    const saved = savedFiles();
    await attachmentList();
    fireEvent.click(screen.getByRole("button", { name: "report.pdf" }));
    const versions = await screen.findByRole("list", { name: "Versions of report.pdf" });
    removeMe(api, hub.id);

    fireEvent.click(within(versions).getByRole("button", { name: "Download version 2" }));
    expect(await within(versions).findByText("Hub access required")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Download diagram.png" }));
    await waitFor(() => expect(screen.getAllByText("Hub access required")).toHaveLength(2));
    expect(saved).toEqual([]);
  });
});

/** The page's content showing diagram.png as an image and linking report.pdf. */
const SHOWING_BOTH = '<p><img src="attachment:att-picture"></p><p><a href="attachment:att-report">report.pdf</a></p>';

/** The confirmation of a deletion, once asked for. */
const confirmation = () => screen.findByRole("dialog", { name: "Delete attachment" });

async function askToDelete(filename: string) {
  fireEvent.click(within(await attachmentList()).getByRole("button", { name: `Delete ${filename}` }));
  return confirmation();
}

/** The body of the page, where its attachment references are. */
const pageBody = () => document.querySelector<HTMLElement>(".prose-content")!;

describe("deleting an attachment from the page", () => {
  it.each<HubRole>(["editor", "admin"])("offers a member with hub role %s a delete control on each attachment", async (role) => {
    renderThePage(role);

    const list = await attachmentList();
    expect(within(list).getByRole("button", { name: "Delete report.pdf" })).toBeTruthy();
    expect(within(list).getByRole("button", { name: "Delete diagram.png" })).toBeTruthy();
  });

  it.each<[string, HubRole, boolean]>([
    ["a viewer", "viewer", false],
    ["an editor in an archived hub", "editor", true],
    ["a hub administrator in an archived hub", "admin", true],
  ])("offers no delete control to %s", async (_who, role, archived) => {
    renderThePage(role, { archived });

    const list = await attachmentList();
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(within(list).queryByRole("button", { name: /delete/i })).toBeNull();
  });

  it("offers no control that deletes one version", async () => {
    renderThePage("admin");
    await attachmentList();

    fireEvent.click(screen.getByRole("button", { name: "report.pdf" }));

    const versions = await screen.findByRole("list", { name: "Versions of report.pdf" });
    expect(within(versions).getAllByRole("listitem")).toHaveLength(3);
    expect(within(versions).queryByRole("button", { name: /delete/i })).toBeNull();
  });

  it("says the deletion is final, how many versions go, and that this page shows the attachment", async () => {
    renderThePage("editor", { content: SHOWING_BOTH });

    const dialog = await askToDelete("report.pdf");

    expect(dialog.textContent).toContain("Deleting report.pdf is final");
    expect(dialog.textContent).toContain("its 3 versions");
    expect(dialog.textContent).toContain("This page shows this attachment; it will be shown as unavailable.");
  });

  it("says that this page does not show an attachment its content holds no reference to", async () => {
    renderThePage("editor", { content: '<p><a href="attachment:att-report">report.pdf</a></p>' });

    const dialog = await askToDelete("diagram.png");

    expect(dialog.textContent).toContain("Deleting diagram.png is final");
    expect(dialog.textContent).toContain("its 1 version");
    expect(dialog.textContent).toContain("This page does not show this attachment.");
    expect(dialog.textContent).not.toContain("it will be shown as unavailable");
  });

  it("changes nothing when cancelled", async () => {
    const { api } = renderThePage("editor");
    const remove = vi.spyOn(api.attachments, "remove");

    const dialog = await askToDelete("report.pdf");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(remove).not.toHaveBeenCalled();
    expect(within(await attachmentList()).getAllByRole("listitem")).toHaveLength(2);
    expect(api.state.attachments).toHaveLength(2);
  });

  it("takes the attachment off the list and shows an image and a link of it in the page as unavailable, without reloading", async () => {
    const { api, hub } = renderThePage("admin", { content: SHOWING_BOTH });
    savedFiles();
    await waitFor(() => expect(pageBody().querySelector("img")?.getAttribute("src")).toBe("blob:test/file"));
    await attachmentList();
    const remove = vi.spyOn(api.attachments, "remove");
    const fetchedAgain = [vi.spyOn(api.pages, "get"), vi.spyOn(api.attachments, "list")];

    fireEvent.click(within(await askToDelete("diagram.png")).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(within(screen.getByRole("list", { name: "Attachments" })).getAllByRole("listitem")).toHaveLength(1));
    expect(remove).toHaveBeenCalledWith(hub.id, PAGE, PICTURE.id);
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(pageBody().querySelector("img")?.getAttribute("data-unavailable")).toBe("true"));
    expect(pageBody().querySelector("img")?.getAttribute("src")).toBe("attachment:att-picture");
    expect(pageBody().querySelector("a")?.hasAttribute("data-unavailable")).toBe(false);

    fireEvent.click(within(await askToDelete("report.pdf")).getByRole("button", { name: "Delete" }));

    expect(await screen.findByText("This page has no attachments.")).toBeTruthy();
    await waitFor(() => expect(pageBody().querySelector("a")?.getAttribute("data-unavailable")).toBe("true"));
    // Neither the page nor the list was asked for again.
    for (const spy of fetchedAgain) expect(spy).not.toHaveBeenCalled();
  });

  it("stands below the page's path and its Edit, Add child page, Move page and Delete, for the page's creator", async () => {
    const { api, hub, page } = seedThePage("editor");
    const guides = fakePage({ hub_id: hub.id, title: "Guides" });
    api.state.pages.push(guides);
    Object.assign(page, { parent_id: guides.id, created_by_id: api.state.currentUser!.id });
    renderSeeded(api);

    const list = await attachmentList();
    expect(within(list).getByRole("button", { name: "Delete report.pdf" })).toBeTruthy();
    const path = screen.getByRole("navigation", { name: "Page path" });
    expect(within(path).getByRole("link", { name: "Guides" })).toBeTruthy();
    for (const control of ["Edit page", "Add child page", "Move page", "Delete page"]) {
      expect(screen.getByTitle(control)).toBeTruthy();
    }
  });

  it("shows the server's refusal of a hub archived meanwhile, and leaves the list as it was", async () => {
    const { api, hub } = renderThePage("editor", { content: SHOWING_BOTH });
    const dialog = await askToDelete("report.pdf");
    api.state.hubs.find((h) => h.id === hub.id)!.archived_at = "2026-11-19T09:00:00Z";
    api.refuse("attachments.remove", new ApiError("Hub is read-only", 403));

    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));

    expect(await within(dialog).findByText("Hub is read-only")).toBeTruthy();
    expect(within(screen.getByRole("list", { name: "Attachments" })).getAllByRole("listitem")).toHaveLength(2);
    expect(pageBody().querySelector("a")?.hasAttribute("data-unavailable")).toBe(false);
    expect(api.state.attachments).toHaveLength(2);
  });
});

/** Takes the signed-in member out of the hub, as a hub administrator elsewhere would: the server refuses them from then on. */
function removeMe(api: FakeApi, hubId: string) {
  const me = api.state.currentUser!.id;
  api.state.members = api.state.members.filter((m) => !(m.hub_id === hubId && m.user_id === me));
  for (const method of ["attachments.versions", "attachments.download", "attachments.downloadVersion"] as const) {
    api.refuse(method, hubAccessRequired());
  }
}
