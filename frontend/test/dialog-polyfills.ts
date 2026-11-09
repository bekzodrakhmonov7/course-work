/**
 * jsdom (26.x) reflects `<dialog open>` but has no `show()`, `showModal()` or
 * `close()`. Import this module at the top of any test that renders a Modal.
 *
 * The polyfill toggles the `open` attribute and fires `close` the way the
 * browser does. It does not trap focus, fire `cancel` on Escape or paint a
 * backdrop: tests dispatch `cancel` themselves to stand in for Escape.
 */
if (typeof HTMLDialogElement !== "undefined") {
  const proto = HTMLDialogElement.prototype as HTMLDialogElement & { returnValue: string };
  if (!proto.showModal) {
    proto.showModal = function showModal(this: HTMLDialogElement) {
      if (this.open) throw new DOMException("The dialog is already open.", "InvalidStateError");
      this.setAttribute("open", "");
    };
  }
  if (!proto.show) {
    proto.show = function show(this: HTMLDialogElement) {
      this.setAttribute("open", "");
    };
  }
  if (!proto.close) {
    proto.close = function close(this: HTMLDialogElement, returnValue?: string) {
      if (!this.open) return;
      this.removeAttribute("open");
      if (returnValue !== undefined) this.returnValue = returnValue;
      // The browser queues the close event as a task; a microtask is close enough.
      queueMicrotask(() => this.dispatchEvent(new Event("close")));
    };
  }
}

export {};
