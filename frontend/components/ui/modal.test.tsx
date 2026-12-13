import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StrictMode } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Modal } from "./modal";

afterEach(cleanup);

/** Escape inside a modal dialog reaches the page as the browser's `cancel` event. */
function pressEscape(dialog: HTMLElement) {
  fireEvent(dialog, new Event("cancel", { cancelable: true }));
}

function renderModal(props: { isOpen?: boolean; onClose?: () => void } = {}) {
  const onClose = props.onClose ?? vi.fn();
  const utils = render(
    <Modal isOpen={props.isOpen ?? true} onClose={onClose} title="Create Thing">
      <input aria-label="Name" />
    </Modal>
  );
  return { ...utils, onClose };
}

describe("Modal", () => {
  it("opens as a modal dialog named after its title", () => {
    renderModal();
    const dialog = screen.getByRole("dialog", { name: "Create Thing" }) as HTMLDialogElement;
    expect(dialog.tagName).toBe("DIALOG");
    expect(dialog.open).toBe(true);
    expect(screen.getByLabelText("Name")).toBeTruthy();
  });

  it("puts focus in the first control of the body, not on the close button", () => {
    renderModal();
    expect(document.activeElement).toBe(screen.getByLabelText("Name"));
  });

  it("skips hidden and disabled controls when choosing where focus goes", () => {
    render(
      <Modal isOpen onClose={vi.fn()} title="Attach">
        <input type="file" aria-label="File" />
        <input aria-label="Locked" disabled />
        <button type="button">Choose a file</button>
      </Modal>
    );
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Choose a file" }));
  });

  it("puts focus on the chosen radio button of a group, where Tab would land, not on the first one", () => {
    render(
      <Modal isOpen onClose={vi.fn()} title="Pick">
        <input type="radio" name="place" aria-label="First" readOnly />
        <input type="radio" name="place" aria-label="Second" checked readOnly />
      </Modal>
    );
    expect(document.activeElement).toBe(screen.getByLabelText("Second"));
  });

  it("asks to close on Escape, on the close button and on a backdrop click, not on a click inside", () => {
    const { onClose } = renderModal();
    const dialog = screen.getByRole("dialog");
    pressEscape(dialog);
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalledTimes(2);
    fireEvent.click(dialog);
    expect(onClose).toHaveBeenCalledTimes(3);
    fireEvent.click(screen.getByLabelText("Name"));
    expect(onClose).toHaveBeenCalledTimes(3);
  });

  it("stays open when onClose leaves isOpen alone, even if the browser closed the dialog itself", async () => {
    const { onClose } = renderModal({ onClose: vi.fn() });
    const dialog = screen.getByRole("dialog") as HTMLDialogElement;

    pressEscape(dialog);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(dialog.open).toBe(true);

    // A second Escape without user activation can skip `cancel` and close outright.
    dialog.close();
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(dialog.open).toBe(true));
    expect(screen.getByRole("dialog")).toBe(dialog);
  });

  it("survives StrictMode's effect replay without asking to close", async () => {
    // Dev builds run mount -> cleanup -> mount; the cleanup's close() fires an
    // asynchronous `close` event that must not be taken for a user's Escape.
    const onClose = vi.fn();
    render(
      <StrictMode>
        <Modal isOpen onClose={onClose} title="Create Thing">
          <input aria-label="Name" />
        </Modal>
      </StrictMode>
    );
    const dialog = screen.getByRole("dialog") as HTMLDialogElement;
    await new Promise((r) => setTimeout(r, 10));
    expect(onClose).not.toHaveBeenCalled();
    expect(dialog.open).toBe(true);
  });

  it("closes the dialog when isOpen flips and returns focus to the element that opened it", () => {
    const trigger = document.createElement("button");
    trigger.textContent = "Open";
    document.body.appendChild(trigger);
    trigger.focus();
    expect(document.activeElement).toBe(trigger);

    const { rerender } = render(
      <Modal isOpen onClose={() => {}} title="Create Thing">
        <input aria-label="Name" />
      </Modal>
    );
    screen.getByLabelText("Name").focus();
    expect(document.activeElement).not.toBe(trigger);

    rerender(
      <Modal isOpen={false} onClose={() => {}} title="Create Thing">
        <input aria-label="Name" />
      </Modal>
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger);
    trigger.remove();
  });

  it("shows what it is over its title, which still names the dialog alone, and its closing bar under its body", () => {
    render(
      <Modal isOpen onClose={vi.fn()} title="Before you ask" eyebrow="AI notice" footer={<button type="button">Done</button>}>
        <p>Its text.</p>
      </Modal>
    );
    const dialog = screen.getByRole("dialog", { name: "Before you ask" });
    expect(dialog.textContent).toMatch(/AI notice.*Before you ask.*Its text\..*Done/);
    expect(screen.getByRole("button", { name: "Done" }).compareDocumentPosition(screen.getByText("Its text."))).toBe(
      Node.DOCUMENT_POSITION_PRECEDING
    );
  });
});
