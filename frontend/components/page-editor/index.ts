/**
 * Page editor module: writing a page's title and content and saving them.
 *
 * - `PageEditor` is the whole editing screen for both the create and the edit
 *   route: topbar with save, title, Tiptap content, link and attach modals.
 *   Its Tiptap configuration is `editorExtensions()` from page-content, so it
 *   offers exactly the formats that survive a save.
 * - `EditorToolbar` is the formatting bar above the content. It follows the
 *   editor through a selector, so typing re-renders the bar alone; the
 *   commands it offers are the `TOOLBAR_ITEMS` data.
 *
 * Only `PageEditor` is exported: the toolbar is its implementation and is
 * tested at its own interface inside this folder.
 */
export { PageEditor } from "./page-editor";
export type { PageEditorMode } from "./page-editor";
