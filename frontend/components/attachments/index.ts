/**
 * Attachment module: everything the frontend knows about attachments in
 * page content lives behind this index.
 *
 * - `useAttachments` brings references inside a container to life
 *   (images fetched with the session, downloads for file links, unavailable marks).
 * - `insertAttachment` puts an uploaded attachment into a Tiptap editor.
 * - `AttachFileModal` picks, checks and uploads a file.
 * - `AttachmentList` lists a page's attachments and their versions; `DeleteAttachment` deletes one, after a
 *   confirmation that says whether the page shows it (`attachmentsReferencedIn` reads that from its content).
 * - `useAttachmentDownload` is the download path for places outside page
 *   content, such as chat sources.
 * - The reference scheme constants let the content schema whitelist the
 *   `attachment:` protocol, and `app/globals.css` styles attachment links by
 *   the same prefix (`a[href^="attachment:"]`), without repeating the string
 *   in code. The reference is the only contract: no class, no data attribute.
 */
export {
  ATTACHMENT_PROTOCOL,
  ATTACHMENT_REF_PREFIX,
  attachmentsReferencedIn,
  parseAttachmentRef,
  toAttachmentRef,
} from "./ref";
export { useAttachments } from "./use-attachments";
export type { UseAttachmentsOptions } from "./use-attachments";
export { insertAttachment } from "./insert-attachment";
export { AttachFileModal } from "./attach-file-modal";
export { AttachmentList, NotSearchableMark } from "./attachment-list";
export type { AttachmentListProps } from "./attachment-list";
export { DeleteAttachment } from "./delete-attachment";
export { useAttachmentDownload } from "./download";
export type { DownloadAttachment } from "./download";
