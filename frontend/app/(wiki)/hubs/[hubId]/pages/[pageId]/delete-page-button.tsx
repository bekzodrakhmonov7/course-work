"use client";

import { useState, type ReactNode } from "react";
import { Icon } from "@/components/ui/icon";
import { useAsyncAction } from "@/components/ui/use-async-action";

/**
 * Two-step delete: the icon asks for a confirmation, saying `consequence`, before `onConfirm` runs.
 * On success the reader navigates away; a rejection is shown beside the icon
 * until the next attempt.
 */
export function DeletePageButton({
  onConfirm,
  onOpen,
  consequence,
}: {
  onConfirm: () => Promise<void>;
  /**
   * Runs as the confirmation opens, to bring `consequence` up to date; the consequence is shown once it is done
   * (failing, it leaves the consequence as it was).
   */
  onOpen?: () => Promise<void>;
  /** What deleting does, shown beside the confirmation. */
  consequence?: ReactNode;
}) {
  const [confirming, setConfirming] = useState(false);
  const [opening, setOpening] = useState(false);
  const remove = useAsyncAction(onConfirm, { fallback: "Failed to delete page" });

  async function open() {
    setConfirming(true);
    if (!onOpen) return;
    setOpening(true);
    try {
      await onOpen();
    } catch {
      // The consequence known before is shown instead.
    } finally {
      setOpening(false);
    }
  }

  async function handleConfirm() {
    await remove.run();
    // Either way the confirmation is spent: back to the icon (with the error, if any).
    setConfirming(false);
  }

  const error = remove.error ? (
    <span role="alert" className="max-w-[240px] truncate text-xs font-medium text-[#BA1A1A]" title={remove.error}>
      {remove.error}
    </span>
  ) : null;

  if (!confirming) {
    return (
      <div className="flex items-center gap-2">
        {error}
        <button
          onClick={() => void open()}
          className="p-2 text-[#737686] hover:bg-[#FFDAD6] hover:text-[#BA1A1A] rounded-full transition-all scale-95 active:opacity-80"
          title="Delete page"
        >
          <Icon name="delete" />
        </button>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-1">
      {consequence && !opening && (
        <p role="note" className="mr-2 max-w-[360px] text-xs text-[#434655]">
          {consequence}
        </p>
      )}
      <button
        onClick={() => void handleConfirm()}
        disabled={remove.pending || opening}
        className="px-2 py-1 text-xs font-medium text-white bg-[#BA1A1A] rounded-md hover:bg-[#9D1818] transition-colors"
      >
        {remove.pending ? "Deleting..." : "Confirm"}
      </button>
      <button
        onClick={() => setConfirming(false)}
        disabled={remove.pending}
        className="px-2 py-1 text-xs font-medium text-[#737686] hover:bg-[#EAEDFF] rounded-md transition-colors"
      >
        Cancel
      </button>
    </div>
  );
}
