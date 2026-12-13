import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it } from "vitest";
import { Editor } from "@tiptap/core";
import type { AttachmentPublic } from "@/lib/api";
import { editorExtensions } from "@/components/page-content";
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
    is_searchable: true,
    version_count: 1,
    current_version_number: 1,
    index_status: null,
    ...overrides,
  };
}

let editor: Editor | null = null;

function makeEditor(content = "<p>hello</p>") {
  const element = document.createElement("div");
  document.body.appendChild(element);
  editor = new Editor({
    element,
    extensions: editorExtensions(),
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
    expect(html).not.toContain("title=");
    expect(html).not.toContain("https://");
  });

  it("inserts a file attachment as a plain link whose href is the attachment reference", () => {
    const ed = makeEditor();
    insertAttachment(
      ed,
      attachment({ id: "doc-1", filename: "report.pdf", content_type: "application/pdf" })
    );
    const html = ed.getHTML();
    expect(html).toContain('href="attachment:doc-1"');
    expect(html).not.toContain("class=");
    expect(html).toContain(">report.pdf</a>");
  });

  it("leaves a space after a file link so typing continues outside it", () => {
    const ed = makeEditor("<p></p>");
    insertAttachment(ed, attachment({ id: "doc-1", filename: "report.pdf" }));
    expect(ed.getText()).toBe("report.pdf ");
  });
});
