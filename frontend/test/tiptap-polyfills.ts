/**
 * jsdom lacks the layout APIs ProseMirror touches while mounting an editor.
 * Import this module at the top of any test that constructs a Tiptap Editor.
 */
const emptyRect = () =>
  ({ x: 0, y: 0, top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0, toJSON: () => ({}) }) as DOMRect;

const emptyRectList = () => {
  const list = [] as unknown as DOMRectList;
  return Object.assign(list, { item: () => null });
};

if (typeof Range !== "undefined") {
  if (!Range.prototype.getClientRects) Range.prototype.getClientRects = emptyRectList;
  if (!Range.prototype.getBoundingClientRect) Range.prototype.getBoundingClientRect = emptyRect;
}
if (typeof HTMLElement !== "undefined" && !HTMLElement.prototype.getClientRects) {
  HTMLElement.prototype.getClientRects = emptyRectList;
}
if (typeof document !== "undefined" && !document.elementFromPoint) {
  document.elementFromPoint = () => null;
}

export {};
