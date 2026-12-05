import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { AttachmentPublic } from "@/lib/api";
import { attachmentBytesKey, fakeHub, fakeMembership, fakePage } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../../layout";
import PageLayout from "../layout";
import PageEditorPage from "./page";

// WikiProviders and the screens read the hub and the page from the route.
const params: { hubId?: string; pageId?: string } = {};
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}`,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

/** The object URLs made so far, by URL: jsdom makes none of its own. */
let objectUrls: Map<string, Blob>;

beforeEach(() => {
  objectUrls = new Map();
  Object.assign(URL, {
    createObjectURL: (blob: Blob) => {
      const url = `blob:test/${objectUrls.size + 1}`;
      objectUrls.set(url, blob);
      return url;
    },
    revokeObjectURL: () => {},
  });
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  delete params.hubId;
  delete params.pageId;
});

const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const CHART_1 = new Uint8Array([...PNG, 1]);
const CHART_2 = new Uint8Array([...PNG, 2]);

function attachment(overrides: Partial<AttachmentPublic>): AttachmentPublic {
  return {
    id: "att-1",
    page_id: "page-1",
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

const CHART = attachment({
  id: "att-chart",
  filename: "chart.png",
  content_type: "image/png",
  file_size: CHART_1.length,
  is_image: true,
  is_searchable: false,
});
const REPORT = attachment({ id: "att-report", filename: "report.pdf", content_type: "application/pdf" });

/** The editor of the page "Doc", holding `content` and the attachments chart.png and report.pdf, for an editor. */
async function openTheEditor(content: string) {
  const hub = fakeHub({ name: "Docs" });
  const page = fakePage({ id: "page-1", hub_id: hub.id, title: "Doc", content, attachments: [CHART, REPORT] });
  params.hubId = hub.id;
  params.pageId = page.id;
  const { api, user } = signedInFakeApi({
    hubs: [hub],
    pages: [page],
    attachments: [CHART, REPORT],
    attachmentBytes: { [attachmentBytesKey(CHART.id, 1)]: new Blob([CHART_1], { type: "image/png" }) },
  });
  api.state.members.push(fakeMembership(hub.id, user.id, "editor"));
  // The server keeps a file of a name the page has as that attachment's next version, and answers with the attachment.
  vi.spyOn(api.attachments, "upload").mockImplementation(async (_hubId, pageId, file) => {
    const named = api.state.attachments.find((a) => a.page_id === pageId && a.filename === file.name)!;
    const next = named.version_count + 1;
    const answered = { ...named, version_count: next, current_version_number: next, file_size: file.size };
    api.state.attachments = api.state.attachments.map((a) => (a.id === named.id ? answered : a));
    api.state.attachmentBytes[attachmentBytesKey(named.id, next)] = new Blob([file], { type: named.content_type });
    return answered;
  });
  const rendered = renderWithApi(
    <WikiProviders>
      <HubLayout>
        <PageLayout>
          <PageEditorPage />
        </PageLayout>
      </HubLayout>
    </WikiProviders>,
    api
  );
  await screen.findByPlaceholderText("Page title");
  const editor = () => rendered.container.querySelector<HTMLElement>(".ProseMirror")!;
  return { api, page, editor };
}

/** Upload `name`, of the type the browser gives it, through the Attach dialog with the button it offers, `button`, and close the dialog. */
async function attach(name: string, bytes: BlobPart, button: "Upload" | "Upload & Insert", type = "") {
  fireEvent.click(screen.getByTitle("Attach file"));
  await screen.findByText("Choose a file to upload");
  fireEvent.change(screen.getByLabelText("File to attach"), { target: { files: [new File([bytes], name, { type })] } });
  await screen.findByText(/will become version/);
  fireEvent.click(screen.getByRole("button", { name: new RegExp(`${button.replace("&", "\\&")}$`) }));
  fireEvent.click(await screen.findByRole("button", { name: "Done" }));
}

/** A blob's bytes. FileReader, since jsdom's Blob has no `arrayBuffer()`. */
function bytesOf(blob: Blob): Promise<number[]> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(Array.from(new Uint8Array(reader.result as ArrayBuffer)));
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(blob);
  });
}

/** The bytes the image now shows. */
async function shownBytes(img: HTMLImageElement): Promise<number[]> {
  const blob = objectUrls.get(img.getAttribute("src") ?? "");
  return blob ? bytesOf(blob) : [];
}

describe("a new version uploaded in the editor of a page", () => {
  it("shows in the image the page already shows, and no second image is inserted", async () => {
    const { editor } = await openTheEditor('<p>Sales</p><img src="attachment:att-chart">');
    const [img] = Array.from(editor().querySelectorAll("img"));
    await waitFor(async () => expect(await shownBytes(img)).toEqual(Array.from(CHART_1)));

    await attach("chart.png", CHART_2, "Upload", "image/png");

    await waitFor(async () => {
      const shown = editor().querySelectorAll("img");
      expect(shown).toHaveLength(1);
      expect(await shownBytes(shown[0])).toEqual(Array.from(CHART_2));
    });
  });

  it("is linked through the link the page has, and no second link is inserted", async () => {
    const { api, editor } = await openTheEditor('<p>See <a href="attachment:att-report">report.pdf</a>.</p>');
    const save = vi.spyOn(api.pages, "update");

    await attach("report.pdf", "%PDF-1.4\n%corrected", "Upload");
    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    expect(editor().querySelectorAll('a[href="attachment:att-report"]')).toHaveLength(1);
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    expect(save.mock.calls[0][2].content?.match(/attachment:att-report/g)).toHaveLength(1);
  });

  it("is inserted when the page's content neither shows nor links the attachment", async () => {
    const { editor } = await openTheEditor("<p>Sales</p>");

    await attach("report.pdf", "%PDF-1.4\n%corrected", "Upload & Insert");

    await waitFor(() => expect(editor().querySelectorAll('a[href="attachment:att-report"]')).toHaveLength(1));
  });
});
