import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError, type AttachmentPublic, type AttachmentVersionPublic, type HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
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
    ...overrides,
  };
}

/** report.pdf in three versions, the third current, and one picture in one version. */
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
});
const REPORT_VERSIONS: AttachmentVersionPublic[] = [
  { version_number: 3, file_size: 2048, uploaded_by_name: "Ada Editor", created_at: "2026-11-03T09:00:00Z", is_current: true },
  { version_number: 2, file_size: 1536, uploaded_by_name: "Bo Admin", created_at: "2026-11-02T09:00:00Z", is_current: false },
  { version_number: 1, file_size: 1024, uploaded_by_name: null, created_at: "2026-11-01T09:00:00Z", is_current: false },
];

/**
 * The reader of the page "Doc" of the hub "Docs" as a member with `role` sees it, below the providers, the hub
 * gate and the page gate, as in the app. The page holds `attachments`, report.pdf and diagram.png unless told.
 */
function renderThePage(
  role: HubRole,
  options: { attachments?: AttachmentPublic[]; archived?: boolean } = {}
) {
  const seeded = seedThePage(role, options);
  renderSeeded(seeded.api);
  return seeded;
}

/** The hub "Docs" and its page "Doc" as `renderThePage` has them, not yet rendered. */
function seedThePage(
  role: HubRole,
  { attachments = [REPORT, PICTURE], archived = false }: { attachments?: AttachmentPublic[]; archived?: boolean } = {}
) {
  const hub = fakeHub({ name: "Docs", archived_at: archived ? "2026-11-17T09:30:00Z" : null });
  const page = fakePage({ id: PAGE, hub_id: hub.id, title: "Doc", content: "<p>Body</p>", attachments });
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
    await api.attachments.upload(hub.id, page.id, new File(["{\\rtf1\\ansi Oolong.}"], "letter.rtf"));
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

/** Takes the signed-in member out of the hub, as a hub administrator elsewhere would. */
function removeMe(api: FakeApi, hubId: string) {
  const me = api.state.currentUser!.id;
  api.state.members = api.state.members.filter((m) => !(m.hub_id === hubId && m.user_id === me));
}
