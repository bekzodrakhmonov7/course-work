import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { useAuth } from "@/components/auth-provider";
import { ApiError } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { AttachFileModal } from "./attach-file-modal";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const NOT_ACCEPTED =
  "This type of file is not accepted. Accepted: pdf, docx, doc, xlsx, pptx, rtf, md, txt, csv, json, yaml, yml, png, jpg, jpeg, gif, webp.";
const NOT_ANSWERED = "The assistant will not answer from this file.";
const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0]);
const PDF = "%PDF-1.4\n%report";

/** The dialog, once the session is restored, for an editor of a page. */
function Harness(props: Parameters<typeof AttachFileModal>[0]) {
  const { user } = useAuth();
  return user ? <AttachFileModal {...props} /> : null;
}

/**
 * The dialog open on a page that already holds `attached`, each name with its number of versions; `beforeOpening` sets
 * up the API.
 */
async function openDialog(attached: [name: string, versions: number][] = [], beforeOpening?: (api: FakeApi) => void) {
  const editor = fakeUser({ email: "editor@example.com" });
  const hub = fakeHub({ name: "Tea" });
  const page = fakePage({ hub_id: hub.id, title: "Oolong" });
  const { api } = signedInFakeApi({
    currentUser: editor,
    hubs: [hub],
    pages: [page],
    members: [fakeMembership(hub.id, editor.id, "editor")],
  });
  for (const [filename, versions] of attached) {
    const at = new Date().toISOString();
    api.state.attachments.push({
      id: `att-${filename}`,
      page_id: page.id,
      filename,
      content_type: "application/octet-stream",
      file_size: 1,
      created_by_id: editor.id,
      created_at: at,
      updated_at: at,
      is_image: false,
      is_searchable: true,
      version_count: versions,
      current_version_number: versions,
      index_status: null,
    });
  }
  beforeOpening?.(api);
  const onUploaded = vi.fn();
  const onClose = vi.fn();
  renderWithApi(
    <Harness hubId={hub.id} pageId={page.id} shownOrLinked={new Set()} onClose={onClose} onUploaded={onUploaded} />,
    api
  );
  await screen.findByText("Choose a file to upload");
  return { api, onUploaded, onClose };
}

/** Pick a file in the dialog, as the file chooser hands it over: with no type of its own unless given. */
function pick(name: string, bytes: BlobPart, type = "") {
  fireEvent.change(screen.getByLabelText("File to attach"), {
    target: { files: [new File([bytes], name, { type })] },
  });
}

const upload = () => fireEvent.click(screen.getByRole("button", { name: /Upload & Insert$/ }));

/** The server's answer to the upload of a name the page has: the page's attachment, the file its version 2. */
function uploadIsVersion2(api: FakeApi) {
  const [attachment] = api.state.attachments;
  vi.spyOn(api.attachments, "upload").mockResolvedValue({ ...attachment, version_count: 2, current_version_number: 2 });
}

describe("AttachFileModal", () => {
  it.each([
    ["logo.svg", "image/svg+xml"],
    ["page.html", "text/html"],
    ["feed.xml", "text/xml"],
    ["notes", ""],
  ])("refuses %s before sending anything, with the sentence the server would say", async (name, type) => {
    const { api } = await openDialog();

    pick(name, "<svg/>", type);

    expect(screen.getByText(NOT_ACCEPTED)).toBeTruthy();
    expect((screen.getByRole("button", { name: /Upload & Insert$/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(api.state.attachments).toEqual([]);
  });

  it.each([
    ["letter.doc", new Uint8Array([0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1])],
    ["config.YML", "tea: oolong\n"],
    ["notes.md", "# Tea"],
    ["photo.jpg", new Uint8Array([0xff, 0xd8, 0xff, 0xe0])],
  ])("sends %s as it is, though the browser gives it no type: the server tells the type by its name", async (name, bytes) => {
    const { api, onUploaded } = await openDialog();
    const send = vi.spyOn(api.attachments, "upload");

    pick(name, bytes);
    upload();

    await waitFor(() => expect(onUploaded).toHaveBeenCalledTimes(1));
    const [sent] = send.mock.calls.map(([, , file]) => file);
    expect([sent.name, sent.type, sent.size]).toEqual([name, "", new Blob([bytes]).size]);
  });

  it("shows the server's refusal in the server's own words", async () => {
    const { api, onUploaded } = await openDialog();
    api.refuse("attachments.upload", new ApiError("The content of this file does not match its name.", 415));

    pick("pic.png", "<html><script>alert(1)</script></html>", "image/png");
    upload();

    expect(await screen.findByText("The content of this file does not match its name.")).toBeTruthy();
    expect(onUploaded).not.toHaveBeenCalled();
    expect(api.state.attachments).toEqual([]);
  });

  it("names no size limit of its own and sends an image of 11 MB, which it once refused", async () => {
    const { onUploaded } = await openDialog();
    expect(screen.queryByText(/ up to /)).toBeNull();

    const image = new Uint8Array(11 * 1024 * 1024);
    image.set(PNG);
    pick("photo.png", image);

    expect((screen.getByRole("button", { name: /Upload & Insert$/ }) as HTMLButtonElement).disabled).toBe(false);
    upload();
    await waitFor(() => expect(onUploaded).toHaveBeenCalledTimes(1));
  });

  it("leaves the size to the server and shows its refusal of a file above the limit", async () => {
    const { api, onUploaded } = await openDialog();
    api.refuse("attachments.upload", new ApiError("This file is too large. The limit is 25 MB.", 413));

    pick("scan.pdf", new Uint8Array(25 * 1024 * 1024 + 1));
    upload();

    expect(await screen.findByText("This file is too large. The limit is 25 MB.")).toBeTruthy();
    expect(onUploaded).not.toHaveBeenCalled();
    expect(api.state.attachments).toEqual([]);
  });

  it.each(["letter.doc", "letter.RTF", "scan.png", "scan.jpg", "scan.jpeg", "scan.gif", "scan.webp"])(
    "says, once %s is picked and before it is sent, that the assistant will not answer from it",
    async (name) => {
      const { api } = await openDialog();
      expect(screen.queryByText(NOT_ANSWERED)).toBeNull();

      pick(name, "bytes");

      expect(screen.getByText(NOT_ANSWERED)).toBeTruthy();
      expect(api.state.attachments).toEqual([]);
    }
  );

  it.each(["report.pdf", "report.docx", "sheet.xlsx", "slides.pptx", "data.csv", "notes.md", "notes.txt", "data.json", "config.yaml", "config.yml"])(
    "says nothing about answers once %s, of a searchable type, is picked",
    async (name) => {
      await openDialog();

      pick(name, "bytes");

      expect(screen.getByText(name)).toBeTruthy();
      expect(screen.queryByText(NOT_ANSWERED)).toBeNull();
    }
  );

  it("says nothing about answers once the picked file that was not searchable is removed", async () => {
    await openDialog();
    pick("scan.png", PNG);

    fireEvent.click(screen.getByTitle("Remove"));

    expect(screen.queryByText(NOT_ANSWERED)).toBeNull();
  });

  it("uploads an image whose content is what its name says", async () => {
    const { onUploaded } = await openDialog();

    pick("pic.png", PNG, "image/png");
    upload();

    await waitFor(() => expect(onUploaded).toHaveBeenCalledTimes(1));
    expect(onUploaded.mock.calls[0][0]).toMatchObject({ filename: "pic.png", content_type: "image/png", is_image: true });
  });

  it("says, before sending, that a file of a name the page has will become its next version", async () => {
    const { api } = await openDialog([["report.pdf", 2]]);

    pick("Report.PDF", PDF);

    expect(await screen.findByText("This file will become version 3 of report.pdf.")).toBeTruthy();
    expect(api.state.attachments.map((a) => a.version_count)).toEqual([2]);
  });

  it("says nothing of versions for a name the page does not have", async () => {
    await openDialog([["report.pdf", 1]]);

    pick("report.txt", "tea");

    expect(await screen.findByText("report.txt")).toBeTruthy();
    expect(screen.queryByText(/will become version/)).toBeNull();
  });

  it("says both, before sending, for a new version of a type that is not searchable", async () => {
    await openDialog([["scan.png", 1]]);

    pick("SCAN.png", PNG);

    expect(await screen.findByText("This file will become version 2 of scan.png.")).toBeTruthy();
    expect(screen.getByText(NOT_ANSWERED)).toBeTruthy();
  });

  it("says afterwards which version the upload created, and closes when told", async () => {
    const { api, onUploaded, onClose } = await openDialog([["report.pdf", 1]]);
    uploadIsVersion2(api);

    pick("report.pdf", PDF);
    await screen.findByText("This file will become version 2 of report.pdf.");
    upload();

    expect(await screen.findByText("Uploaded as version 2 of report.pdf.")).toBeTruthy();
    expect(onUploaded.mock.calls[0][0]).toMatchObject({ filename: "report.pdf", version_count: 2 });
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("says which version the upload created while answers still come from an earlier one", async () => {
    // The new version waits for the indexing worker: the server answers that the current version is still the first.
    const { api, onUploaded } = await openDialog([["report.pdf", 1]]);
    const [report] = api.state.attachments;
    vi.spyOn(api.attachments, "upload").mockResolvedValue({
      ...report,
      filename: "Report.PDF",
      version_count: 2,
      current_version_number: 1,
    });

    pick("Report.PDF", PDF);
    await screen.findByText("This file will become version 2 of report.pdf.");
    upload();

    expect(await screen.findByText("Uploaded as version 2 of Report.PDF.")).toBeTruthy();
    expect(onUploaded.mock.calls[0][0]).toMatchObject({ current_version_number: 1 });
  });

  it("says when it could not load the page's attachments, and uploads all the same", async () => {
    const { onUploaded } = await openDialog([["report.pdf", 1]], (api) => {
      vi.spyOn(api.attachments, "list").mockRejectedValue(new ApiError("Service unavailable", 503));
      uploadIsVersion2(api);
    });

    expect(await screen.findByText("Service unavailable")).toBeTruthy();
    pick("report.pdf", PDF);
    upload();

    await waitFor(() => expect(onUploaded).toHaveBeenCalledTimes(1));
    expect(onUploaded.mock.calls[0][0]).toMatchObject({ version_count: 2 });
  });

  it("closes at once after a first upload of a name", async () => {
    const { onUploaded, onClose } = await openDialog();

    pick("report.pdf", PDF);
    upload();

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(onUploaded).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/Uploaded as version/)).toBeNull();
  });
});
