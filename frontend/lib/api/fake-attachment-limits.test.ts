import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

const MB = 1024 * 1024;
const TOO_LARGE = { status: 413, message: "This file is too large. The limit is 25 MB." };

/** An editor of a page, uploading to it. */
function editorOfAPage() {
  const editor = fakeUser({ email: "editor@example.com" });
  const hub = fakeHub({ name: "Tea" });
  const page = fakePage({ hub_id: hub.id, title: "Oolong" });
  const api = createFakeApi({
    users: [editor],
    currentUser: editor,
    hubs: [hub],
    pages: [page],
    members: [fakeMembership(hub.id, editor.id, "editor")],
  });
  const upload = (name: string, size: number, opening: string) => {
    const bytes = new Uint8Array(size);
    bytes.set(Array.from(opening, (c) => c.charCodeAt(0)));
    return api.attachments.upload(hub.id, page.id, new File([bytes], name));
  };
  return { api, upload };
}

describe("the size limit of the fake API, as the server's default", () => {
  it("accepts an image and a document of 25 MB and refuses one byte more with the server's sentence", async () => {
    const { api, upload } = editorOfAPage();

    expect(await upload("scan.pdf", 25 * MB, "%PDF-")).toMatchObject({ file_size: 25 * MB });
    await expect(upload("scan.pdf", 25 * MB + 1, "%PDF-")).rejects.toMatchObject(TOO_LARGE);
    await expect(upload("photo.gif", 25 * MB + 1, "GIF89a")).rejects.toMatchObject(TOO_LARGE);

    expect(api.state.attachments.map((a) => a.filename)).toEqual(["scan.pdf"]);
  });

  it("judges the size after the type and before the content, as the server does", async () => {
    const { upload } = editorOfAPage();

    await expect(upload("logo.svg", 25 * MB + 1, "<svg")).rejects.toMatchObject({ status: 415 });
    await expect(upload("scan.pdf", 25 * MB + 1, "not a pdf")).rejects.toMatchObject(TOO_LARGE);
  });
});

/**
 * A ZIP archive holding `members`, each stored empty but declaring `size` bytes unpacked: in its local header
 * and in the archive's central directory, which is where the server reads the sizes.
 */
function archiveDeclaring(members: [name: string, size: number][]): Uint8Array<ArrayBuffer> {
  const parts: Uint8Array[] = [];
  const directory: Uint8Array[] = [];
  let offset = 0;
  for (const [name, size] of members) {
    const encoded = new TextEncoder().encode(name);
    const local = new Uint8Array(30 + encoded.length);
    const localView = new DataView(local.buffer);
    localView.setUint32(0, 0x04034b50, true);
    localView.setUint32(22, size, true);
    localView.setUint16(26, encoded.length, true);
    local.set(encoded, 30);
    const entry = new Uint8Array(46 + encoded.length);
    const entryView = new DataView(entry.buffer);
    entryView.setUint32(0, 0x02014b50, true);
    entryView.setUint32(24, size, true);
    entryView.setUint16(28, encoded.length, true);
    entryView.setUint32(42, offset, true);
    entry.set(encoded, 46);
    parts.push(local);
    directory.push(entry);
    offset += local.length;
  }
  const directorySize = directory.reduce((total, entry) => total + entry.length, 0);
  const end = new Uint8Array(22);
  const endView = new DataView(end.buffer);
  endView.setUint32(0, 0x06054b50, true);
  endView.setUint16(8, members.length, true);
  endView.setUint16(10, members.length, true);
  endView.setUint32(12, directorySize, true);
  endView.setUint32(16, offset, true);
  const archive = new Uint8Array(offset + directorySize + end.length);
  let at = 0;
  for (const part of [...parts, ...directory, end]) {
    archive.set(part, at);
    at += part.length;
  }
  return archive;
}

describe("the limit on unpacked size of the fake API, as the server's default", () => {
  const TOO_LARGE_UNPACKED = { status: 413, message: "This file is too large when unpacked. The limit is 100 MB." };

  it("refuses a Word, Excel or PowerPoint file whose archive declares more than 100 MB in all, and accepts 100 MB", async () => {
    const { api } = editorOfAPage();
    const [hub, page] = [api.state.hubs[0], api.state.pages[0]];
    const upload = (name: string, archive: Uint8Array<ArrayBuffer>) => api.attachments.upload(hub.id, page.id, new File([archive], name));

    expect(
      await upload("letter.docx", archiveDeclaring([["[Content_Types].xml", MB], ["word/document.xml", 99 * MB]]))
    ).toMatchObject({ filename: "letter.docx" });
    await expect(
      upload("letter.docx", archiveDeclaring([["[Content_Types].xml", MB], ["word/document.xml", 99 * MB + 1]]))
    ).rejects.toMatchObject(TOO_LARGE_UNPACKED);
    await expect(upload("sheet.xlsx", archiveDeclaring([["xl/a.xml", 60 * MB], ["xl/b.xml", 60 * MB]]))).rejects.toMatchObject(
      TOO_LARGE_UNPACKED
    );
    await expect(upload("slides.pptx", archiveDeclaring([["ppt/slide.xml", 101 * MB]]))).rejects.toMatchObject(
      TOO_LARGE_UNPACKED
    );

    expect(api.state.attachments.map((a) => a.filename)).toEqual(["letter.docx"]);
  });

  it("judges the unpacked size after the content, as the server does", async () => {
    const { api } = editorOfAPage();
    const [hub, page] = [api.state.hubs[0], api.state.pages[0]];

    await expect(
      api.attachments.upload(hub.id, page.id, new File([archiveDeclaring([["xl/a.xml", 200 * MB]])], "letter.docx"))
    ).rejects.toMatchObject({ status: 415, message: "The content of this file does not match its name." });
  });
});
