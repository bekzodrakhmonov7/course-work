import type { Editor } from "@tiptap/core";
import type { AttachmentPublic } from "@/lib/api";
import { FILE_ATTACHMENT_CLASS, toAttachmentRef } from "./ref";

/**
 * Puts an attachment into page content at the cursor: an image node for
 * images, a `.file-attachment` link for everything else. Both carry the
 * attachment reference, never a signed link.
 */
export function insertAttachment(editor: Editor, attachment: AttachmentPublic): void {
  const ref = toAttachmentRef(attachment);
  if (attachment.is_image) {
    editor
      .chain()
      .focus()
      .setImage({ src: ref, alt: attachment.filename, title: attachment.filename })
      .run();
    return;
  }
  editor
    .chain()
    .focus()
    // One fragment of two text nodes: Tiptap inserts a lone text node with the
    // marks at the cursor, which would stretch the link over the trailing space.
    .insertContent([
      {
        type: "text",
        text: attachment.filename,
        marks: [{ type: "link", attrs: { href: ref, class: FILE_ATTACHMENT_CLASS } }],
      },
      { type: "text", text: " " },
    ])
    .run();
}
