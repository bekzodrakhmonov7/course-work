import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { FormModal } from "./form-modal";

afterEach(cleanup);

function deferred() {
  let resolve!: () => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<void>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function renderModal(opts: { onSubmit: () => void | Promise<void>; onClose?: () => void; disabled?: boolean }) {
  const onClose = opts.onClose ?? vi.fn();
  render(
    <FormModal
      title="Create Thing"
      isOpen
      onClose={onClose}
      onSubmit={opts.onSubmit}
      submitLabel="Create"
      pendingLabel="Creating..."
      disabled={opts.disabled}
      errorFallback="Failed to create thing"
    >
      <input aria-label="Name" />
    </FormModal>
  );
  return { onClose };
}

describe("FormModal", () => {
  it("renders title, fields and the two footer buttons", () => {
    renderModal({ onSubmit: vi.fn() });
    expect(screen.getByRole("heading", { name: "Create Thing" })).toBeTruthy();
    expect(screen.getByLabelText("Name")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Create" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeTruthy();
  });

  it("submits on primary click, shows the pending label and disables both buttons meanwhile, then closes", async () => {
    const gate = deferred();
    const onSubmit = vi.fn(() => gate.promise);
    const { onClose } = renderModal({ onSubmit });

    fireEvent.click(screen.getByRole("button", { name: "Create" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);

    const pendingButton = await screen.findByRole("button", { name: /Creating/ });
    expect((pendingButton as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Cancel" }) as HTMLButtonElement).disabled).toBe(true);

    // Cancel is ignored while pending.
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).not.toHaveBeenCalled();

    gate.resolve();
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
  });

  it("submits on Enter inside a field", () => {
    const onSubmit = vi.fn();
    renderModal({ onSubmit });
    fireEvent.submit(screen.getByLabelText("Name"));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("shows the rejection message and stays open", async () => {
    const onSubmit = vi.fn(async () => {
      throw new Error("Name already taken");
    });
    const { onClose } = renderModal({ onSubmit });

    fireEvent.click(screen.getByRole("button", { name: "Create" }));
    expect(await screen.findByText("Name already taken")).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
    expect((screen.getByRole("button", { name: "Create" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("uses the fallback for a rejection without a message", async () => {
    renderModal({
      onSubmit: async () => {
        throw "nope";
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create" }));
    expect(await screen.findByText("Failed to create thing")).toBeTruthy();
  });

  it("keeps the primary button disabled while the caller says the form is invalid", () => {
    const onSubmit = vi.fn();
    renderModal({ onSubmit, disabled: true });
    const primary = screen.getByRole("button", { name: "Create" }) as HTMLButtonElement;
    expect(primary.disabled).toBe(true);
    fireEvent.submit(screen.getByLabelText("Name"));
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("closes on Cancel and on Escape when idle", () => {
    const onClose = vi.fn();
    renderModal({ onSubmit: vi.fn(), onClose });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).toHaveBeenCalledTimes(1);
    // Escape inside a modal dialog reaches the page as the browser's `cancel` event.
    fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
