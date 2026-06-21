"use client";

import { useEffect, useRef, useState } from "react";
import { useEditor, EditorContent } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import Image from "@tiptap/extension-image";
import Placeholder from "@tiptap/extension-placeholder";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { AttachFileModal } from "@/components/attach-file-modal";
import {
  useResolveAttachments,
  ATTACHMENT_PREFIX,
} from "@/components/use-resolve-attachments";
import { useAttachmentClicks } from "@/components/use-attachment-clicks";
import type { AttachmentPublic } from "@/lib/api";

interface PageEditorProps {
  initialTitle?: string;
  initialContent?: string;
  hubName: string;
  hubId?: string | null;
  pageId?: string | null;
  token?: string | null;
  initialAttachments?: AttachmentPublic[];
  onSave: (title: string, content: string) => void | Promise<void>;
  onCancel: () => void;
  saveLabel?: string;
  loading?: boolean;
  headerLeft?: React.ReactNode;
  backButton?: React.ReactNode;
}

export function PageEditor({
  initialTitle = "",
  initialContent = "",
  hubName,
  hubId,
  pageId,
  token,
  initialAttachments = [],
  onSave,
  onCancel,
  saveLabel = "Save",
  loading = false,
  headerLeft,
  backButton,
}: PageEditorProps) {
  const [title, setTitle] = useState(initialTitle);
  const [showLinkModal, setShowLinkModal] = useState(false);
  const [showAttachModal, setShowAttachModal] = useState(false);
  const [linkUrl, setLinkUrl] = useState("");
  const [error, setError] = useState("");
  const [attachments, setAttachments] =
    useState<AttachmentPublic[]>(initialAttachments);
  const [editorTick, setEditorTick] = useState(0);
  const editorContainerRef = useRef<HTMLDivElement>(null);

  const canAttach = Boolean(hubId && pageId && token);

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        link: { protocols: ["attachment"] },
      }),
      Image.configure({ inline: false, allowBase64: false }),
      Placeholder.configure({
        placeholder: "Start writing...",
      }),
    ],
    content: initialContent,
    autofocus: "end",
  });

  // Resolve attachment:<uuid> placeholders to fresh signed URLs as the
  // editor re-renders. editorTick bumps on every transaction so newly
  // (re)rendered placeholders get resolved.
  useResolveAttachments({
    containerRef: editorContainerRef,
    hubId,
    pageId,
    token,
    attachments,
    revision: editorTick,
  });

  // Proxy attachment downloads through the backend to avoid CORS.
  useAttachmentClicks({
    containerRef: editorContainerRef,
    hubId,
    pageId,
    token,
    ready: !!editor,
  });

  // Force re-render on every editor transaction so toolbar active-states update
  useEffect(() => {
    if (!editor) return;
    const handler = () => setEditorTick((t) => t + 1);
    editor.on("transaction", handler);
    return () => {
      editor.off("transaction", handler);
    };
  }, [editor]);

  // Update editor content when initialContent changes (for edit mode)
  useEffect(() => {
    if (editor && initialContent && editor.isEmpty) {
      editor.commands.setContent(initialContent);
    }
  }, [editor, initialContent]);

  const handleSave = async () => {
    if (!editor || loading) return;
    setError("");
    try {
      const content = editor.getHTML();
      await onSave(title.trim(), content);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Failed to save";
      setError(message);
      console.error("Save failed:", err);
    }
  };

  const openLinkModal = () => {
    if (!editor) return;
    const existingUrl = editor.getAttributes("link").href as string | undefined;
    setLinkUrl(existingUrl || "");
    setShowLinkModal(true);
  };

  const closeLinkModal = () => {
    setShowLinkModal(false);
    setLinkUrl("");
    editor?.chain().focus().run();
  };

  const applyLink = () => {
    if (!editor) return;
    if (linkUrl.trim()) {
      editor.chain().focus().setLink({ href: linkUrl.trim() }).run();
    } else {
      editor.chain().focus().unsetLink().run();
    }
    closeLinkModal();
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
    const virtualSrc = `${ATTACHMENT_PREFIX}${attachment.id}`;
    if (attachment.is_image) {
      editor
        .chain()
        .focus()
        .setImage({
          src: virtualSrc,
          alt: attachment.filename,
          title: attachment.filename,
        })
        .run();
    } else {
      editor
        .chain()
        .focus()
        .insertContent({
          type: "text",
          text: attachment.filename,
          marks: [
            {
              type: "link",
              attrs: { href: virtualSrc, class: "file-attachment" },
            },
          ],
        })
        .insertContent(" ")
        .run();
    }
    setAttachments((prev) =>
      prev.some((a) => a.id === attachment.id) ? prev : [...prev, attachment]
    );
  };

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
      <header className="flex h-12 shrink-0 items-center justify-between border-b border-[#C3C6D7] bg-white px-4">
        <div className="flex items-center gap-3">
          {backButton}
          <span className="text-[13px] font-medium text-[#0B1C30]">{hubName}</span>
        </div>
        <div className="flex items-center gap-3">
          <button
            className="px-3 py-1.5 text-[13px] font-medium text-[#737686] hover:bg-[#F1F4FF] rounded-lg transition-colors active:scale-[0.98]"
            onClick={onCancel}
            disabled={loading}
          >
            Cancel
          </button>
          <button
            className="px-3 py-1.5 text-[13px] font-medium text-[#2563EB] bg-[#F1F4FF] hover:bg-[#EAEDFF] rounded-lg transition-colors active:scale-[0.98] disabled:opacity-50"
            onClick={handleSave}
            disabled={loading || !title.trim()}
          >
            {loading ? (
              <span className="flex items-center gap-2">
                <Spinner className="h-4 w-4 border-[#2563EB]" />
                {saveLabel}...
              </span>
            ) : (
              <span className="flex items-center gap-2">
                <Icon name="save" />
                {saveLabel}
              </span>
            )}
          </button>
          <div className="w-px h-6 bg-[#C3C6D7]" />
          <button
            className="p-1.5 text-[#737686] hover:bg-[#F1F4FF] rounded-lg transition-colors"
            onClick={onCancel}
            disabled={loading}
          >
            <Icon name="close" />
          </button>
        </div>
      </header>

      {/* Toolbar */}
      <div className="flex items-center gap-1 border-b border-[#C3C6D7] bg-white/80 backdrop-blur-md px-4 py-1.5 sticky top-0 z-20">
        <div className="max-w-5xl mx-auto w-full flex items-center gap-1">
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleBold().run()}
            isActive={editor.isActive("bold")}
            title="Bold"
            icon="format_bold"
          />
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleItalic().run()}
            isActive={editor.isActive("italic")}
            title="Italic"
            icon="format_italic"
          />
          <div className="mx-1 h-5 w-px bg-[#C3C6D7]" />
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleHeading({ level: 1 }).run()}
            isActive={editor.isActive("heading", { level: 1 })}
            title="Heading 1"
            icon="format_h1"
          />
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}
            isActive={editor.isActive("heading", { level: 2 })}
            title="Heading 2"
            icon="format_h2"
          />
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleHeading({ level: 3 }).run()}
            isActive={editor.isActive("heading", { level: 3 })}
            title="Heading 3"
            icon="format_h3"
          />
          <div className="mx-1 h-5 w-px bg-[#C3C6D7]" />
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleBulletList().run()}
            isActive={editor.isActive("bulletList")}
            title="Bullet List"
            icon="format_list_bulleted"
          />
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleOrderedList().run()}
            isActive={editor.isActive("orderedList")}
            title="Ordered List"
            icon="format_list_numbered"
          />
          <div className="mx-1 h-5 w-px bg-[#C3C6D7]" />
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleBlockquote().run()}
            isActive={editor.isActive("blockquote")}
            title="Blockquote"
            icon="format_quote"
          />
          <ToolbarButton
            editor={editor}
            command={() => editor.chain().focus().toggleCodeBlock().run()}
            isActive={editor.isActive("codeBlock")}
            title="Code Block"
            icon="code_blocks"
          />
          <ToolbarButton
            editor={editor}
            command={openLinkModal}
            isActive={editor.isActive("link")}
            title="Link"
            icon="link"
          />
          <ToolbarButton
            editor={editor}
            command={openAttachModal}
            isActive={false}
            title={canAttach ? "Attach file" : "Save the page first to attach files"}
            icon="attach_file"
            disabled={!canAttach}
          />
          <div className="flex-1" />
        </div>
      </div>

      {/* Editor Area */}
      <div className="flex flex-1 overflow-hidden">
        <div className="flex flex-1 flex-col max-w-5xl mx-auto w-full">
          {error && (
            <div className="mx-8 mt-3 rounded-lg bg-red-50 border border-red-200 p-2.5 text-sm text-[#BA1A1A] flex items-start gap-2">
              <Icon name="error" className="text-[18px] shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}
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

      {/* Link Modal */}
      <Modal
        isOpen={showLinkModal}
        onClose={closeLinkModal}
        title={editor?.isActive("link") ? "Edit Link" : "Insert Link"}
      >
        <div className="space-y-5">
          <Input
            label="URL"
            type="url"
            placeholder="https://example.com"
            value={linkUrl}
            onChange={(e) => setLinkUrl(e.target.value)}
            autoFocus
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                applyLink();
              }
            }}
          />
          <div className="flex items-center gap-3 pt-2">
            <button
              className="flex-1 px-4 py-2 text-sm font-medium text-white bg-[#2563EB] hover:bg-[#1D4ED8] rounded-lg transition-colors active:scale-[0.98]"
              onClick={applyLink}
            >
              {editor?.isActive("link") ? "Update Link" : "Add Link"}
            </button>
            {editor?.isActive("link") && (
              <button
                className="px-4 py-2 text-sm font-medium text-[#BA1A1A] bg-red-50 hover:bg-red-100 rounded-lg transition-colors active:scale-[0.98]"
                onClick={removeLink}
              >
                Remove
              </button>
            )}
            <button
              className="px-4 py-2 text-sm font-medium text-[#737686] hover:bg-[#F1F4FF] rounded-lg transition-colors active:scale-[0.98]"
              onClick={closeLinkModal}
            >
              Cancel
            </button>
          </div>
        </div>
      </Modal>

      {canAttach && hubId && pageId && token && (
        <AttachFileModal
          isOpen={showAttachModal}
          onClose={() => {
            setShowAttachModal(false);
            editor?.chain().focus().run();
          }}
          hubId={hubId}
          pageId={pageId}
          token={token}
          onUploaded={handleUploaded}
        />
      )}
    </div>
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
