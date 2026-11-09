"use client";

import { useEffect, useRef, useState } from "react";
import { useEditor, EditorContent } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import Image from "@tiptap/extension-image";
import Placeholder from "@tiptap/extension-placeholder";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { FormModal } from "@/components/ui/form-modal";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { WikiTopbar } from "@/components/shell";
import {
  AttachFileModal,
  ATTACHMENT_PROTOCOL,
  insertAttachment,
  useAttachments,
} from "@/components/attachments";
import { useApi } from "@/components/auth-provider";
import type { AttachmentPublic, PagePublic } from "@/lib/api";

export type PageEditorMode = "create" | "edit";

interface PageEditorProps {
  mode: PageEditorMode;
  hubName: string;
  hubId?: string | null;
  pageId?: string | null;
  /** The page being edited; absent in create mode. */
  initialPage?: Pick<PagePublic, "title" | "content" | "attachments">;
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
  onSave,
  onCancel,
}: PageEditorProps) {
  const api = useApi();
  const copy = MODE_COPY[mode];
  const initialTitle = initialPage?.title ?? "";
  const initialContent = initialPage?.content ?? "";
  const [title, setTitle] = useState(initialTitle);
  const [showLinkModal, setShowLinkModal] = useState(false);
  const [showAttachModal, setShowAttachModal] = useState(false);
  const [linkInitialUrl, setLinkInitialUrl] = useState("");
  const [attachments, setAttachments] = useState<AttachmentPublic[]>(
    initialPage?.attachments ?? []
  );
  const [editorTick, setEditorTick] = useState(0);

  const canAttach = Boolean(hubId && pageId && api);

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        link: { protocols: [ATTACHMENT_PROTOCOL] },
      }),
      Image.configure({ inline: false, allowBase64: false }),
      Placeholder.configure({
        placeholder: "Start writing...",
      }),
    ],
    content: initialContent,
    autofocus: "end",
  });

  // Attachment references in the editor DOM: signed links, downloads, unavailable marks.
  const editorContainerRef = useAttachments({ hubId, pageId, attachments });

  // Re-render on every editor transaction (toolbar active-states).
  useEffect(() => {
    if (!editor) return;
    const handler = () => setEditorTick((t) => t + 1);
    editor.on("transaction", handler);
    return () => {
      editor.off("transaction", handler);
    };
  }, [editor]);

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
      await onSave(title.trim(), editor.getHTML());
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
    setShowAttachModal(true);
  };

  const handleUploaded = (attachment: AttachmentPublic) => {
    if (!editor) return;
    insertAttachment(editor, attachment);
    setAttachments((prev) =>
      prev.some((a) => a.id === attachment.id) ? prev : [...prev, attachment]
    );
  };

  const TOOLBAR_ITEMS = [
    { command: () => editor.chain().focus().toggleBold().run(), isActive: (e: typeof editor) => e.isActive("bold"), title: "Bold", icon: "format_bold", disabled: false },
    { command: () => editor.chain().focus().toggleItalic().run(), isActive: (e: typeof editor) => e.isActive("italic"), title: "Italic", icon: "format_italic", disabled: false },
    { command: () => editor.chain().focus().toggleHeading({ level: 1 }).run(), isActive: (e: typeof editor) => e.isActive("heading", { level: 1 }), title: "Heading 1", icon: "format_h1", disabled: false },
    { command: () => editor.chain().focus().toggleHeading({ level: 2 }).run(), isActive: (e: typeof editor) => e.isActive("heading", { level: 2 }), title: "Heading 2", icon: "format_h2", disabled: false },
    { command: () => editor.chain().focus().toggleHeading({ level: 3 }).run(), isActive: (e: typeof editor) => e.isActive("heading", { level: 3 }), title: "Heading 3", icon: "format_h3", disabled: false },
    { command: () => editor.chain().focus().toggleBulletList().run(), isActive: (e: typeof editor) => e.isActive("bulletList"), title: "Bullet List", icon: "format_list_bulleted", disabled: false },
    { command: () => editor.chain().focus().toggleOrderedList().run(), isActive: (e: typeof editor) => e.isActive("orderedList"), title: "Ordered List", icon: "format_list_numbered", disabled: false },
    { command: () => editor.chain().focus().toggleBlockquote().run(), isActive: (e: typeof editor) => e.isActive("blockquote"), title: "Blockquote", icon: "format_quote", disabled: false },
    { command: () => editor.chain().focus().toggleCodeBlock().run(), isActive: (e: typeof editor) => e.isActive("codeBlock"), title: "Code Block", icon: "code_blocks", disabled: false },
    { command: openLinkModal, isActive: (e: typeof editor) => e.isActive("link"), title: "Link", icon: "link", disabled: false },
    { command: openAttachModal, isActive: () => false, title: canAttach ? "Attach file" : "Save the page first to attach files", icon: "attach_file", disabled: !canAttach },
  ];

  const wordCount = editor
    ? editor.getText().trim().split(/\s+/).filter(Boolean).length
    : 0;
  const charCount = editor ? editor.getText().length : 0;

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

      {/* Toolbar */}
      <div className="flex items-center gap-1 border-b border-[#C3C6D7] bg-white/80 backdrop-blur-md px-4 py-1.5 sticky top-0 z-20">
        <div className="max-w-5xl mx-auto w-full flex items-center gap-1">
          {TOOLBAR_ITEMS.map((item, i) => (
            <ToolbarButton
              key={item.icon}
              editor={editor}
              command={item.command}
              isActive={item.isActive(editor)}
              title={item.title}
              icon={item.icon}
              disabled={item.disabled}
            />
          ))}
          <div className="flex-1" />
        </div>
      </div>

      {/* Editor Area */}
      <div className="flex flex-1 overflow-hidden">
        <div className="flex flex-1 flex-col max-w-5xl mx-auto w-full">
          <div className="mx-8 mt-3">
            <ErrorBanner message={save.error} />
          </div>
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

      {showAttachModal && hubId && pageId && (
        <AttachFileModal
          onClose={() => {
            setShowAttachModal(false);
            editor?.chain().focus().run();
          }}
          hubId={hubId}
          pageId={pageId}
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

function ToolbarButton({
  editor,
  command,
  isActive,
  title,
  icon,
  disabled = false,
}: {
  editor: ReturnType<typeof useEditor>;
  command: () => void;
  isActive: boolean;
  title: string;
  icon: string;
  disabled?: boolean;
}) {
  if (!editor) return null;
  return (
    <button
      onClick={command}
      title={title}
      disabled={disabled}
      className={`rounded-lg p-1.5 transition-colors ${
        isActive
          ? "bg-[#2563EB] text-white shadow-sm"
          : "text-[#737686] hover:bg-[#F1F4FF] hover:text-[#0B1C30]"
      } ${disabled ? "cursor-not-allowed opacity-40 hover:bg-transparent hover:text-[#737686]" : ""}`}
    >
      <Icon name={icon} />
    </button>
  );
}
