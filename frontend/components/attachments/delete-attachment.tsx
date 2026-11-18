"use client";

import { useState } from "react";
import { useApi } from "@/components/auth-provider";
import { FormModal } from "@/components/ui/form-modal";
import { Icon } from "@/components/ui/icon";
import { ApiError, type AttachmentPublic } from "@/lib/api";

export interface DeleteAttachmentProps {
  hubId: string;
  pageId: string;
  attachment: AttachmentPublic;
  /** Whether the page's content shows the attachment as an image or links to it. */
  shownByThePage: boolean;
  /** Called once the server has deleted the attachment. */
  onDeleted: () => void;
}

/**
 * Deletes an attachment as a whole, every attachment version with it, after a confirmation that says so and
 * says whether the page is left with an unavailable attachment. There is no deleting one version.
 *
 * A refusal of the server is shown in the confirmation, in its own words, and nothing changes.
 */
export function DeleteAttachment({ hubId, pageId, attachment, shownByThePage, onDeleted }: DeleteAttachmentProps) {
  const api = useApi();
  const [confirming, setConfirming] = useState(false);
  const label = `Delete ${attachment.filename}`;
  const versions = attachment.version_count;

  async function remove() {
    if (!api) throw new ApiError("Authentication required", 401);
    await api.attachments.remove(hubId, pageId, attachment.id);
    onDeleted();
  }

  return (
    <>
      <button
        type="button"
        aria-label={label}
        title={label}
        onClick={() => setConfirming(true)}
        className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-[#565E74] hover:bg-[#FFDAD6] hover:text-[#BA1A1A] transition-colors"
      >
        <Icon name="delete" className="text-[20px]" />
      </button>
      {confirming && (
        <FormModal
          title="Delete attachment"
          isOpen
          onClose={() => setConfirming(false)}
          onSubmit={remove}
          submitLabel="Delete"
          pendingLabel="Deleting..."
          errorFallback="Could not delete the attachment"
        >
          <p className="text-sm text-[#434655]">
            Deleting <span className="font-medium text-[#0B1C30]">{attachment.filename}</span> is final:{" "}
            {versions === 1 ? "its 1 version is" : `its ${versions} versions are`} deleted with it and cannot be
            restored.
          </p>
          <p className="text-sm text-[#434655]">
            {shownByThePage
              ? "This page shows this attachment; it will be shown as unavailable."
              : "This page does not show this attachment."}
          </p>
        </FormModal>
      )}
    </>
  );
}
