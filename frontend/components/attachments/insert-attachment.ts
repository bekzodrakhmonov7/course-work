import type { Editor } from "@tiptap/core";
import type { AttachmentPublic } from "@/lib/api";
import { toAttachmentRef } from "./ref";

/**
 * Puts an attachment into page content at the cursor: an image node for
 * images, a link for everything else. Both carry the attachment reference
 * (`attachment:<id>`), never a signed link, and nothing else: the backend
 * keeps only `href` on links and `src`/`alt` on images, and the stylesheet
 * recognises attachment links by that `href` prefix.
 */
export function insertAttachment(editor: Editor, attachment: AttachmentPublic): void {
  const ref = toAttachmentRef(attachment);
  if (attachment.is_image) {
    editor
      .chain()
      .focus()
      .setImage({ src: ref, alt: attachment.filename })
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
        marks: [{ type: "link", attrs: { href: ref } }],
      },
      { type: "text", text: " " },
    ])
    .run();
}
