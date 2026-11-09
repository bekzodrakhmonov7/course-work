"use client";

import { useState } from "react";
import { Icon } from "@/components/ui/icon";
import { useAsyncAction } from "@/components/ui/use-async-action";

/**
 * Two-step delete: the icon asks for a confirmation before `onConfirm` runs.
 * On success the reader navigates away; a rejection is shown beside the icon
 * until the next attempt.
 */
export function DeletePageButton({ onConfirm }: { onConfirm: () => Promise<void> }) {
  const [confirming, setConfirming] = useState(false);
  const remove = useAsyncAction(onConfirm, { fallback: "Failed to delete page" });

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
          onClick={() => setConfirming(true)}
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
      <button
        onClick={() => void handleConfirm()}
        disabled={remove.pending}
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
