import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

const NOT_ACCEPTED = {
  status: 415,
  message:
    "This type of file is not accepted. Accepted: pdf, docx, doc, xlsx, pptx, rtf, md, txt, csv, json, yaml, yml, png, jpg, jpeg, gif, webp.",
};
const DOES_NOT_MATCH = { status: 415, message: "The content of this file does not match its name." };
const NAME_NOT_VALID = { status: 400, message: "This file name is not valid." };

const bytes = (...values: number[]) => new Uint8Array(values);
const PDF = "%PDF-1.4\n%notes";
const PNG = bytes(0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0);
const JPEG = bytes(0xff, 0xd8, 0xff, 0xe0, 0, 0);
const DOCX = "PK\u0003\u0004[Content_Types].xml...PK\u0003\u0004word/document.xml";
const XLSX = "PK\u0003\u0004[Content_Types].xml...PK\u0003\u0004xl/workbook.xml";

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
  const upload = (name: string, content: BlobPart, type = "") =>
    api.attachments.upload(hub.id, page.id, new File([content], name, { type }));
  return { api, upload };
}

describe("uploading to the fake API, as to the server", () => {
  it.each([
    ["report.pdf", PDF, "application/pdf"],
    ["letter.DOCX", DOCX, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
    ["sheet.xlsx", XLSX, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
    ["pic.png", PNG, "image/png"],
    ["photo.jpeg", JPEG, "image/jpeg"],
    ["notes.md", "# Tea", "text/markdown"],
    ["notes.txt", "﻿Улун", "text/plain"],
    ["broken.json", '{"tea":', "application/json"],
    ["config.yml", "tea: oolong", "application/x-yaml"],
  ])("tells %s by its extension, whatever type the browser gives it", async (name, content, told) => {
    const { upload } = editorOfAPage();

    for (const declared of ["", "text/html"]) {
      expect(await upload(name, content, declared)).toMatchObject({ filename: name, content_type: told });
    }
  });

  it("refuses an extension that tells no accepted type", async () => {
    const { api, upload } = editorOfAPage();

    for (const name of ["logo.svg", "page.html", "page.htm", "feed.xml", "setup.exe"]) {
      await expect(upload(name, "<svg/>", "image/svg+xml"), name).rejects.toMatchObject(NOT_ACCEPTED);
    }
    expect(api.state.attachments).toEqual([]);
  });

  it("refuses content that is not what the name says", async () => {
    const { api, upload } = editorOfAPage();

    for (const [name, content] of [
      ["pic.png", PDF],
      ["report.pdf", PNG],
      ["sheet.xlsx", DOCX],
      ["notes.txt", "<!DOCTYPE html><html></html>"],
      ["notes.txt", "<svg onload=alert(1)>"],
      ["notes.txt", bytes(0xc0, 0xaf)],
      ["notes.txt", "tea\u0000"],
    ] as const) {
      await expect(upload(name, content), name).rejects.toMatchObject(DOES_NOT_MATCH);
    }
    expect(api.state.attachments).toEqual([]);
  });

  it("accepts a Markdown file that opens with HTML, which the other text types are refused for", async () => {
    const { api, upload } = editorOfAPage();

    for (const opening of ['<p align="center">\n  <img src="logo.png">\n</p>', "<div>\n\n# Tea\n</div>", "<!-- generated -->"]) {
      expect(await upload("README.md", `${opening}\n# Tea`)).toMatchObject({ content_type: "text/markdown" });
    }
    for (const name of ["tea.csv", "tea.json", "tea.yaml"]) {
      await expect(upload(name, "<html><body>tea</body></html>"), name).rejects.toMatchObject(DOES_NOT_MATCH);
    }
    expect(api.state.attachments.map((a) => a.filename)).toEqual(["README.md"]);
  });

  it("refuses a file name that is not valid, before its type, and keeps a valid one trimmed", async () => {
    const { api, upload } = editorOfAPage();

    for (const name of ["   ", "notes", ".txt", "x".repeat(252) + ".txt", "../logo.svg", "tea\\notes.txt", "bell\u0007.txt"]) {
      await expect(upload(name, "tea"), JSON.stringify(name)).rejects.toMatchObject(NAME_NOT_VALID);
    }
    expect(api.state.attachments).toEqual([]);

    expect(await upload("  notes.txt ", "tea")).toMatchObject({ filename: "notes.txt" });
  });

  it("counts a name's length in characters, as the server does, not in UTF-16 units", async () => {
    const { upload } = editorOfAPage();
    // 255 characters, of which 251 take two UTF-16 units each.
    const longest = "🍵".repeat(251) + ".txt";

    expect(await upload(longest, "tea")).toMatchObject({ filename: longest });
    await expect(upload("🍵" + longest, "tea")).rejects.toMatchObject(NAME_NOT_VALID);
  });
});

describe("uploading a name the page has to the fake API, as to the server", () => {
  it("adds a version of that attachment, in any letter case, under the name as last uploaded", async () => {
    const { api, upload } = editorOfAPage();
    const first = await upload("Straße.pdf", PDF);

    const again = await upload(" STRASSE.PDF ", PDF + "\n%corrected");
    const other = await upload("strasse.txt", "tea");

    expect(again).toMatchObject({ id: first.id, filename: "STRASSE.PDF", version_count: 2 });
    expect(other).toMatchObject({ version_count: 1 });
    // The worker's step makes the newest version of each current.
    api.makeCurrent();
    const hubId = api.state.hubs[0].id;
    const listed = await api.attachments.list(hubId, first.page_id);
    expect(listed.map((a) => [a.filename, a.version_count, a.current_version_number, a.file_size]).sort()).toEqual([
      ["STRASSE.PDF", 2, 2, PDF.length + 11],
      ["strasse.txt", 1, 1, 3],
    ]);
    const versions = await api.attachments.versions(hubId, first.page_id, first.id);
    expect(versions.map((v) => [v.version_number, v.file_size, v.is_current])).toEqual([
      [2, PDF.length + 11, true],
      [1, PDF.length, false],
    ]);
    // The page carries its attachments as they now are.
    expect(api.state.pages[0].attachments.map((a) => a.filename)).toEqual(["STRASSE.PDF", "strasse.txt"]);
  });
});
