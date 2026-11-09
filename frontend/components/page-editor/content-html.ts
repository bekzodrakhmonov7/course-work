// What the editor hands to `onSave`.

const TRAILING_EMPTY_PARAGRAPHS = /(?:<p>(?:<br[^>]*>)?<\/p>\s*)+$/;

/**
 * Drop the empty paragraphs at the end of the editor's HTML. Tiptap keeps one
 * after the last block so the caret has somewhere to go; stored, it would show
 * as a blank line at the bottom of every page. A document that is nothing but
 * empty paragraphs becomes "", which the reader shows as "No content yet."
 */
export function stripTrailingEmptyParagraphs(html: string): string {
  return html.replace(TRAILING_EMPTY_PARAGRAPHS, "");
}
