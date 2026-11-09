import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it } from "vitest";
import { Editor } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import Image from "@tiptap/extension-image";
import type { AttachmentPublic } from "@/lib/api";
import { ATTACHMENT_PROTOCOL, FILE_ATTACHMENT_CLASS } from "./ref";
import { insertAttachment } from "./insert-attachment";

function attachment(overrides: Partial<AttachmentPublic>): AttachmentPublic {
  return {
    id: "att-1",
    page_id: "page-1",
    filename: "file.bin",
    content_type: "application/octet-stream",
    file_size: 1,
    created_by_id: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    is_image: false,
    ...overrides,
  };
}

let editor: Editor | null = null;

function makeEditor(content = "<p>hello</p>") {
  const element = document.createElement("div");
  document.body.appendChild(element);
  editor = new Editor({
    element,
    extensions: [
      StarterKit.configure({ link: { protocols: [ATTACHMENT_PROTOCOL] } }),
      Image.configure({ inline: false, allowBase64: false }),
    ],
    content,
  });
  return editor;
}

afterEach(() => {
  editor?.destroy();
  editor = null;
  document.body.innerHTML = "";
});

describe("insertAttachment", () => {
  it("inserts an image attachment as an image node whose src is the attachment reference", () => {
    const ed = makeEditor();
    insertAttachment(
      ed,
      attachment({ id: "img-1", filename: "pic.png", content_type: "image/png", is_image: true })
    );
    const html = ed.getHTML();
    expect(html).toContain('src="attachment:img-1"');
    expect(html).toContain('alt="pic.png"');
    expect(html).not.toContain("https://");
  });

  it("inserts a file attachment as a link carrying the file-attachment class", () => {
    const ed = makeEditor();
    insertAttachment(
      ed,
      attachment({ id: "doc-1", filename: "report.pdf", content_type: "application/pdf" })
    );
    const html = ed.getHTML();
    expect(html).toContain('href="attachment:doc-1"');
    expect(html).toContain(`class="${FILE_ATTACHMENT_CLASS}"`);
    expect(html).toContain(">report.pdf</a>");
  });

  it("leaves a space after a file link so typing continues outside it", () => {
    const ed = makeEditor("<p></p>");
    insertAttachment(ed, attachment({ id: "doc-1", filename: "report.pdf" }));
    expect(ed.getText()).toBe("report.pdf ");
  });
});
