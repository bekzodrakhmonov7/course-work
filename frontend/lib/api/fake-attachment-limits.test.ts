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
