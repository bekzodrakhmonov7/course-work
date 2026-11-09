"use client";

import { useState } from "react";
import { Icon } from "@/components/ui/icon";

/** Two-step delete: the icon asks for a confirmation before `onConfirm` runs. */
export function DeletePageButton({ onConfirm }: { onConfirm: () => Promise<void> }) {
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);

  if (!confirming) {
    return (
      <button
        onClick={() => setConfirming(true)}
        className="p-2 text-[#737686] hover:bg-[#FFDAD6] hover:text-[#BA1A1A] rounded-full transition-all scale-95 active:opacity-80"
        title="Delete page"
      >
        <Icon name="delete" />
      </button>
    );
  }

  return (
    <div className="flex items-center gap-1">
      <button
        onClick={async () => {
          setDeleting(true);
          try {
            await onConfirm();
          } finally {
            // On success the reader navigates away; on failure or a silent
            // return the button must not stay on "Deleting...".
            setDeleting(false);
            setConfirming(false);
          }
        }}
        disabled={deleting}
        className="px-2 py-1 text-xs font-medium text-white bg-[#BA1A1A] rounded-md hover:bg-[#9D1818] transition-colors"
      >
        {deleting ? "Deleting..." : "Confirm"}
      </button>
      <button
        onClick={() => setConfirming(false)}
        className="px-2 py-1 text-xs font-medium text-[#737686] hover:bg-[#EAEDFF] rounded-md transition-colors"
      >
        Cancel
      </button>
    </div>
  );
}
