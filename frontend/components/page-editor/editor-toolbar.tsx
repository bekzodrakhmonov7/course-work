"use client";

import type { Editor } from "@tiptap/core";
import { useEditorState } from "@tiptap/react";
import { Icon } from "@/components/ui/icon";
import { TOOLBAR_ITEMS } from "./toolbar-items";

export interface EditorToolbarProps {
  editor: Editor;
  /** Open the link modal (the editor owns it). */
  onLink: () => void;
  /** Open the attach-file modal (the editor owns it). */
  onAttach: () => void;
  /** False until the page exists on the server: attachments belong to a saved page. */
  canAttach: boolean;
}

/** Which buttons are "on" for the current selection, keyed by item id plus `link`. */
type ActiveFlags = Record<string, boolean>;

function selectActiveFlags(editor: Editor): ActiveFlags {
  const flags: ActiveFlags = { link: editor.isActive("link") };
  for (const item of TOOLBAR_ITEMS) flags[item.id] = item.isActive(editor);
  return flags;
}

/**
 * The formatting toolbar above the page editor. Subscribes to the editor
 * through a selector, so a keystroke re-renders this bar only, and only when
 * some button's active state actually flips.
 */
export function EditorToolbar({ editor, onLink, onAttach, canAttach }: EditorToolbarProps) {
  const active = useEditorState({
    editor,
    selector: ({ editor: e }) => selectActiveFlags(e),
  });

  return (
    <div className="flex items-center gap-1 border-b border-[#C3C6D7] bg-white/80 backdrop-blur-md px-4 py-1.5 sticky top-0 z-20">
      <div className="max-w-5xl mx-auto w-full flex items-center gap-1">
        {TOOLBAR_ITEMS.map((item) => (
          <ToolbarButton
            key={item.id}
            onClick={() => item.run(editor)}
            isActive={active[item.id]}
            title={item.title}
            icon={item.icon}
          />
        ))}
        <ToolbarButton onClick={onLink} isActive={active.link} title="Link" icon="link" />
        <ToolbarButton
          onClick={onAttach}
          isActive={false}
          title={canAttach ? "Attach file" : "Save the page first to attach files"}
          icon="attach_file"
          disabled={!canAttach}
        />
        <div className="flex-1" />
      </div>
    </div>
  );
}

function ToolbarButton({
  onClick,
  isActive,
  title,
  icon,
  disabled = false,
}: {
  onClick: () => void;
  isActive: boolean;
  title: string;
  icon: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      aria-pressed={isActive}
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
