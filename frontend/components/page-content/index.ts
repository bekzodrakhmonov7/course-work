/**
 * Page content module: how stored page HTML becomes what a reader sees.
 *
 * - `renderPageHtml` is the pure renderer: sanitise, give every heading an
 *   id, and collect the table of contents, in one pass over one fragment.
 * - `plainTextPreview` is the one place that turns page HTML into text for
 *   cards and lists.
 * - `PageContent` is the reader's main area: body with working anchors,
 *   attachment references brought to life, table of contents beside it.
 * - `useVersionHistory` owns version browsing for one page; `VersionHistory`
 *   (trigger + dropdown) and `ViewingVersionBanner` (older version on screen,
 *   restore) are the presentational pieces it drives.
 *
 * - `editorExtensions` is the page editor's Tiptap configuration, derived
 *   from the same content schema the sanitizer uses, so the editor offers
 *   exactly the formats that survive a save.
 *
 * Sanitising stays private: nothing outside should show page HTML without
 * also getting heading ids.
 */
export { editorExtensions, HEADING_LEVELS } from "./content-schema";
export type { HeadingLevel } from "./content-schema";
export { renderPageHtml, plainTextPreview } from "./render-page-html";
export type { RenderedPage, TocEntry } from "./render-page-html";
export { PageContent } from "./page-content";
export type { PageContentProps } from "./page-content";
export { useVersionHistory } from "./use-version-history";
export type { UseVersionHistoryOptions, VersionHistoryHandle } from "./use-version-history";
export { VersionHistory, ViewingVersionBanner } from "./version-history";
export type { VersionHistoryProps, ViewingVersionBannerProps } from "./version-history";
