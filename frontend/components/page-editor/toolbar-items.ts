import type { Editor } from "@tiptap/core";

/**
 * One formatting command the toolbar offers: how to run it and when it is on.
 * Data only, no React: the toolbar renders these, tests can walk them.
 */
export interface ToolbarItem {
  id: string;
  /** Material Symbols icon name. */
  icon: string;
  /** Tooltip; also how tests find the button. */
  title: string;
  run: (editor: Editor) => void;
  isActive: (editor: Editor) => boolean;
}

/**
 * The nine formatting commands, in toolbar order. Link and attach are not here:
 * they open modals the editor owns, so the toolbar takes them as actions.
 */
export const TOOLBAR_ITEMS: readonly ToolbarItem[] = [
  {
    id: "bold",
    icon: "format_bold",
    title: "Bold",
    run: (e) => e.chain().focus().toggleBold().run(),
    isActive: (e) => e.isActive("bold"),
  },
  {
    id: "italic",
    icon: "format_italic",
    title: "Italic",
    run: (e) => e.chain().focus().toggleItalic().run(),
    isActive: (e) => e.isActive("italic"),
  },
  {
    id: "heading1",
    icon: "format_h1",
    title: "Heading 1",
    run: (e) => e.chain().focus().toggleHeading({ level: 1 }).run(),
    isActive: (e) => e.isActive("heading", { level: 1 }),
  },
  {
    id: "heading2",
    icon: "format_h2",
    title: "Heading 2",
    run: (e) => e.chain().focus().toggleHeading({ level: 2 }).run(),
    isActive: (e) => e.isActive("heading", { level: 2 }),
  },
  {
    id: "heading3",
    icon: "format_h3",
    title: "Heading 3",
    run: (e) => e.chain().focus().toggleHeading({ level: 3 }).run(),
    isActive: (e) => e.isActive("heading", { level: 3 }),
  },
  {
    id: "bulletList",
    icon: "format_list_bulleted",
    title: "Bullet List",
    run: (e) => e.chain().focus().toggleBulletList().run(),
    isActive: (e) => e.isActive("bulletList"),
  },
  {
    id: "orderedList",
    icon: "format_list_numbered",
    title: "Ordered List",
    run: (e) => e.chain().focus().toggleOrderedList().run(),
    isActive: (e) => e.isActive("orderedList"),
  },
  {
    id: "blockquote",
    icon: "format_quote",
    title: "Blockquote",
    run: (e) => e.chain().focus().toggleBlockquote().run(),
    isActive: (e) => e.isActive("blockquote"),
  },
  {
    id: "codeBlock",
    icon: "code_blocks",
    title: "Code Block",
    run: (e) => e.chain().focus().toggleCodeBlock().run(),
    isActive: (e) => e.isActive("codeBlock"),
  },
];
