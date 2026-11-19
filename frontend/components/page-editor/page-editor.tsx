"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useEditor, EditorContent } from "@tiptap/react";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { FormModal } from "@/components/ui/form-modal";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { WikiTopbar } from "@/components/shell";
import { AttachFileModal, attachmentsReferencedIn, insertAttachment, useAttachments } from "@/components/attachments";
import { editorExtensions } from "@/components/page-content";
import { useApi } from "@/components/auth-provider";
import type { AttachmentPublic, PagePublic } from "@/lib/api";
import { stripTrailingEmptyParagraphs } from "./content-html";
import { EditorToolbar } from "./editor-toolbar";

export type PageEditorMode = "create" | "edit";

interface PageEditorProps {
  mode: PageEditorMode;
  hubName: string;
  hubId?: string | null;
  pageId?: string | null;
  /** The page being edited; absent in create mode. */
  initialPage?: Pick<PagePublic, "title" | "content" | "attachments">;
  /** Shown above the title, e.g. where a new page will stand. */
  placement?: ReactNode;
  /** Persist the page. Reject (throw) to show the failure in the editor's banner. */
  onSave: (title: string, content: string) => void | Promise<void>;
  onCancel: () => void;
}

/** Everything the chrome says differently between creating and editing a page. */
const MODE_COPY: Record<
  PageEditorMode,
  { crumb: string; save: string; pending: string; back: string }
> = {
  create: { crumb: "New Page", save: "Create", pending: "Creating...", back: "Back to hub" },
  edit: { crumb: "Edit", save: "Save", pending: "Saving...", back: "Back to page" },
};

export function PageEditor({
  mode,
  hubName,
  hubId,
  pageId,
  initialPage,
  placement,
  onSave,
  onCancel,
}: PageEditorProps) {
  const api = useApi();
  const copy = MODE_COPY[mode];
  const initialTitle = initialPage?.title ?? "";
  const initialContent = initialPage?.content ?? "";
  const [title, setTitle] = useState(initialTitle);
  const [showLinkModal, setShowLinkModal] = useState(false);
  // While the Attach dialog is open: the attachments the content showed or linked when it opened.
  const [attaching, setAttaching] = useState<ReadonlySet<string> | null>(null);
  const [linkInitialUrl, setLinkInitialUrl] = useState("");
  const [attachments, setAttachments] = useState<AttachmentPublic[]>(
    initialPage?.attachments ?? []
  );

  const canAttach = Boolean(hubId && pageId && api);

  const editor = useEditor({
    extensions: editorExtensions(),
    content: initialContent,
    autofocus: "end",
  });

  // Attachment references in the editor DOM: images, downloads, unavailable marks.
  const editorContainerRef = useAttachments({ hubId, pageId, attachments });

  // Set editor content when entering edit mode.
  useEffect(() => {
    if (editor && initialContent && editor.isEmpty) {
      editor.commands.setContent(initialContent);
    }
  }, [editor, initialContent]);

  // The editor owns its save state: pending, re-entry guard, and the banner text.
  const save = useAsyncAction(
    async () => {
      if (!editor) return;
      await onSave(title.trim(), stripTrailingEmptyParagraphs(editor.getHTML()));
    },
    { fallback: "Failed to save" }
  );

  const openLinkModal = () => {
    if (!editor) return;
    const existingUrl = editor.getAttributes("link").href as string | undefined;
    setLinkInitialUrl(existingUrl || "");
    setShowLinkModal(true);
  };

  const closeLinkModal = () => {
    setShowLinkModal(false);
    editor?.chain().focus().run();
  };

  const applyLink = (url: string) => {
    if (!editor) return;
    if (url) {
      editor.chain().focus().setLink({ href: url }).run();
    } else {
      editor.chain().focus().unsetLink().run();
    }
  };

  const removeLink = () => {
    if (!editor) return;
    editor.chain().focus().unsetLink().run();
    closeLinkModal();
  };

  const openAttachModal = () => {
    if (!editor || !canAttach) return;
    setAttaching(attachmentsReferencedIn(editor.getHTML()));
  };

  const handleUploaded = (attachment: AttachmentPublic) => {
    if (!editor) return;
    // A new version of an attachment the content shows or links is shown there through the reference it has.
    if (!attachmentsReferencedIn(editor.getHTML()).has(attachment.id)) insertAttachment(editor, attachment);
    // A new version of an attachment the page has replaces it as it was.
    setAttachments((prev) =>
      prev.some((a) => a.id === attachment.id)
        ? prev.map((a) => (a.id === attachment.id ? attachment : a))
        : [...prev, attachment]
    );
  };

  if (!editor) {
    return (
      <div className="flex flex-1 min-h-0 items-center justify-center bg-white">
        <Spinner className="h-8 w-8" />
      </div>
    );
  }

  return (
    <div className="flex flex-1 min-h-0 flex-col bg-white">
      {/* Header */}
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Hubs", href: "/dashboard" },
          { label: hubName },
          { label: copy.crumb },
        ]}
        actions={
          <div className="flex items-center gap-3">
            <button
              onClick={onCancel}
              disabled={save.pending}
              className="rounded-lg p-1.5 text-[#737686] hover:bg-[#F1F4FF] transition-colors"
              title={copy.back}
            >
              <Icon name="arrow_back" />
            </button>
            <button
              className="px-3 py-1.5 text-[13px] font-medium text-[#737686] hover:bg-[#F1F4FF] rounded-lg transition-colors active:scale-[0.98]"
              onClick={onCancel}
              disabled={save.pending}
            >
              Cancel
            </button>
            <button
              className="px-3 py-1.5 text-[13px] font-medium text-[#2563EB] bg-[#F1F4FF] hover:bg-[#EAEDFF] rounded-lg transition-colors active:scale-[0.98] disabled:opacity-50"
              onClick={() => save.run()}
              disabled={save.pending || !title.trim()}
            >
              {save.pending ? (
                <span className="flex items-center gap-2">
                  <Spinner className="h-4 w-4 border-[#2563EB]" />
                  {copy.pending}
                </span>
              ) : (
                <span className="flex items-center gap-2">
                  <Icon name="save" />
                  {copy.save}
                </span>
              )}
            </button>
          </div>
        }
      />

      <EditorToolbar
        editor={editor}
        onLink={openLinkModal}
        onAttach={openAttachModal}
        canAttach={canAttach}
      />

      {/* Editor Area */}
      <div className="flex flex-1 overflow-hidden">
        <div className="flex flex-1 flex-col max-w-5xl mx-auto w-full">
          <div className="mx-8 mt-3">
            <ErrorBanner message={save.error} />
          </div>
          {placement}
          {/* Title Input */}
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Page title"
            className="border-0 border-b border-[#C3C6D7] px-8 py-4 text-xl font-bold text-[#0B1C30] placeholder:text-[#737686] outline-none ring-0 focus:ring-0 bg-transparent"
            autoFocus={!initialTitle}
          />

          {/* Tiptap Editor */}
          <div ref={editorContainerRef} className="flex-1 overflow-hidden">
            <EditorContent
              editor={editor}
              className="prose-editor h-full px-8 py-5"
            />
          </div>
        </div>
      </div>

      {showLinkModal && (
        <LinkModal
          initialUrl={linkInitialUrl}
          isEditing={editor.isActive("link")}
          onApply={applyLink}
          onRemove={removeLink}
          onClose={closeLinkModal}
        />
      )}

      {attaching && hubId && pageId && (
        <AttachFileModal
          onClose={() => {
            setAttaching(null);
            editor?.chain().focus().run();
          }}
          hubId={hubId}
          pageId={pageId}
          shownOrLinked={attaching}
          onUploaded={handleUploaded}
        />
      )}
    </div>
  );
}

/** Insert or edit a link mark. Mount only while open; the field resets by unmounting. */
function LinkModal({
  initialUrl,
  isEditing,
  onApply,
  onRemove,
  onClose,
}: {
  initialUrl: string;
  isEditing: boolean;
  onApply: (url: string) => void;
  onRemove: () => void;
  onClose: () => void;
}) {
  const [url, setUrl] = useState(initialUrl);
  return (
    <FormModal
      title={isEditing ? "Edit Link" : "Insert Link"}
      isOpen
      onClose={onClose}
      onSubmit={() => onApply(url.trim())}
      submitLabel={isEditing ? "Update Link" : "Add Link"}
      pendingLabel="Applying..."
      extraAction={
        isEditing ? (
          <Button type="button" variant="destructive" onClick={onRemove}>
            Remove
          </Button>
        ) : undefined
      }
    >
      <Input
        label="URL"
        type="url"
        placeholder="https://example.com"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        autoFocus
      />
    </FormModal>
  );
}
