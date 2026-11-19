"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Icon } from "@/components/ui/icon";

interface ModalProps {
  isOpen: boolean;
  /**
   * Asked to close by Escape, the close button or a backdrop click. The
   * caller decides: the dialog stays open until `isOpen` becomes false.
   */
  onClose: () => void;
  title: string;
  /** Panel width. `sm` fits a short form, `lg` a preview. */
  size?: "sm" | "md" | "lg";
  children: ReactNode;
}

const PANEL_WIDTH: Record<NonNullable<ModalProps["size"]>, string> = {
  sm: "max-w-[420px]",
  md: "max-w-[560px]",
  lg: "max-w-[720px]",
};

/** The first thing a keyboard user should land on inside the body. */
const FIRST_CONTROL =
  "input:not([type=hidden]):not([type=file]):not(:disabled), select:not(:disabled), textarea:not(:disabled), button:not(:disabled)";

/**
 * A modal on the native `<dialog>` element: `showModal()` gives it the top
 * layer, the focus trap, Escape and `::backdrop`; the browser returns focus
 * to the opener on `close()`. Mounted only while open, so the children's
 * state resets by unmounting.
 */
export function Modal({ isOpen, onClose, title, size = "sm", children }: ModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  // Read the latest props from native event handlers without re-binding them.
  const isOpenRef = useRef(isOpen);
  const onCloseRef = useRef(onClose);
  isOpenRef.current = isOpen;
  onCloseRef.current = onClose;

  // Mirror `isOpen` onto the dialog, remembering who had focus so it can go
  // back there even when the dialog is unmounted rather than closed.
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!isOpen || !dialog) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!dialog.open) dialog.showModal();
    // showModal() focuses the first focusable element, which is the close
    // button in the header. A form wants its first control instead; React's
    // `autoFocus` cannot say so, because it runs before the dialog is shown.
    const first = bodyRef.current?.querySelector<HTMLElement>(FIRST_CONTROL);
    // Tab into a group of radio buttons lands on the chosen one; so does the dialog.
    const chosen =
      first instanceof HTMLInputElement && first.type === "radio"
        ? [...bodyRef.current!.querySelectorAll<HTMLInputElement>("input[type=radio]:checked:not(:disabled)")].find(
            (r) => r.name === first.name
          )
        : undefined;
    (chosen ?? first)?.focus();
    return () => {
      if (dialog.open) dialog.close();
      if (opener?.isConnected) opener.focus();
    };
  }, [isOpen]);

  if (!isOpen) return null;

  // Escape: the browser asks first. Keep the dialog open and let the caller decide.
  function handleCancel(e: React.SyntheticEvent<HTMLDialogElement>) {
    e.preventDefault();
    onCloseRef.current();
  }

  // The dialog closed without us (a repeated Escape can skip `cancel`). Ask the
  // caller; if it still wants the dialog open after it has had a chance to
  // re-render, show it again. The event arrives asynchronously, so one from
  // our own close() (StrictMode replays the effect, or isOpen flipped) finds
  // the dialog already open again or no longer wanted: stale, ignore it.
  function handleClose() {
    if (!isOpenRef.current || dialogRef.current?.open) return;
    onCloseRef.current();
    setTimeout(() => {
      const dialog = dialogRef.current;
      if (isOpenRef.current && dialog?.isConnected && !dialog.open) dialog.showModal();
    }, 0);
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onCancel={handleCancel}
      onClose={handleClose}
      // A click on the dialog element itself is a click on the backdrop.
      onClick={(e) => {
        if (e.target === e.currentTarget) onCloseRef.current();
      }}
      className={cn(
        "m-auto w-[calc(100%-2rem)] rounded-2xl border border-[#C3C6D7]/50 bg-white p-0 shadow-2xl animate-modal-in",
        "backdrop:bg-[#0B1C30]/40 backdrop:backdrop-blur-sm",
        PANEL_WIDTH[size]
      )}
    >
      <div className="flex items-center justify-between px-5 py-3 border-b border-[#C3C6D7]/50">
        <h2 id={titleId} className="text-base font-semibold text-[#0B1C30]">
          {title}
        </h2>
        <button
          type="button"
          aria-label="Close"
          onClick={onClose}
          className="rounded-lg p-1.5 text-[#737686] hover:bg-[#F1F4FF] transition-colors"
        >
          <Icon name="close" />
        </button>
      </div>
      <div ref={bodyRef} className="px-5 py-4">
        {children}
      </div>
    </dialog>
  );
}
