"use client";

import { useRef, useState } from "react";
import { FormModal } from "@/components/ui/form-modal";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useApi } from "@/components/auth-provider";
import type { AttachmentPublic } from "@/lib/api";
import { attachmentTypeOf } from "@/lib/attachment-types";
import { checkFile, formatSize } from "./allow-list";

interface AttachFileModalProps {
  onClose: () => void;
  hubId: string;
  pageId: string;
  onUploaded: (attachment: AttachmentPublic) => void;
}

interface ChosenFile {
  file: File;
  isImage: boolean;
}

/** Picks, checks and uploads one file. Mount only while open. */
export function AttachFileModal({
  onClose,
  hubId,
  pageId,
  onUploaded,
}: AttachFileModalProps) {
  const api = useApi();
  const [chosen, setChosen] = useState<ChosenFile | null>(null);
  // Allow-list verdict for the picked file; a field error, not a submit error.
  const [pickError, setPickError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  function clearChoice() {
    setChosen(null);
    setPickError("");
    if (inputRef.current) inputRef.current.value = "";
  }

  function handleFileChosen(e: React.ChangeEvent<HTMLInputElement>) {
    setPickError("");
    const file = e.target.files?.[0] ?? null;
    if (!file) {
      setChosen(null);
      return;
    }
    const check = checkFile(file);
    if (!check.ok) {
      setChosen(null);
      setPickError(check.reason);
      return;
    }
    setChosen({ file, isImage: check.isImage });
  }

  async function upload() {
    if (!api || !chosen) throw new Error("Choose a file first");
    const attachment = await api.attachments.upload(hubId, pageId, chosen.file);
    onUploaded(attachment);
  }

  return (
    <FormModal
      title="Attach File"
      isOpen
      onClose={onClose}
      onSubmit={upload}
      submitLabel="Upload & Insert"
      pendingLabel="Uploading..."
      submitIcon="upload"
      disabled={!api || !chosen}
      errorFallback="Failed to upload file"
    >
      <ErrorBanner message={pickError} />

      <input
        ref={inputRef}
        type="file"
        aria-label="File to attach"
        className="hidden"
        onChange={handleFileChosen}
      />

      {chosen ? (
        <div className="flex items-center gap-3 rounded-lg border border-[#C3C6D7] bg-[#F8F9FF] p-2.5">
          <Icon
            name={chosen.isImage ? "image" : "description"}
            className="text-[20px] text-[#2563EB] shrink-0"
          />
          <div className="flex-1 min-w-0">
            <p className="text-sm font-medium text-[#0B1C30] truncate">
              {chosen.file.name}
            </p>
            <p className="text-xs text-[#737686]">{formatSize(chosen.file.size)}</p>
          </div>
          <button
            type="button"
            onClick={clearChoice}
            className="rounded-lg p-1.5 text-[#737686] hover:bg-[#EAEDFF] transition-colors disabled:opacity-50"
            title="Remove"
          >
            <Icon name="close" />
          </button>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="flex w-full flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed border-[#C3C6D7] bg-[#F8F9FF] py-6 text-[#737686] hover:border-[#2563EB] hover:bg-[#F1F4FF] transition-colors"
        >
          <Icon name="attach_file" className="text-[24px]" />
          <span className="text-sm font-medium">Choose a file to upload</span>
          <span className="text-xs">
            Images up to 10 MB, documents up to 50 MB
          </span>
        </button>
      )}
      {chosen && !attachmentTypeOf(chosen.file.name.trim())?.searchable && <NotSearchableNotice />}
    </FormModal>
  );
}

/** Said before a file of a type that is not searchable is sent. DESIGN.md: Body XS, On Surface Variant. */
function NotSearchableNotice() {
  return (
    <p className="flex items-center gap-1.5 text-[13px] text-[#434655]">
      <Icon name="info" className="text-[16px] text-[#565E74] shrink-0" />
      The assistant will not answer from this file.
    </p>
  );
}
