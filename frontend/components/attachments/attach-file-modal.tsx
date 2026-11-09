"use client";

import { useRef, useState } from "react";
import { Modal } from "@/components/ui/modal";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useApi } from "@/components/auth-provider";
import { describeError, type AttachmentPublic } from "@/lib/api";
import { checkFile, formatSize } from "./allow-list";

interface AttachFileModalProps {
  isOpen: boolean;
  onClose: () => void;
  hubId: string;
  pageId: string;
  onUploaded: (attachment: AttachmentPublic) => void;
}

interface ChosenFile {
  file: File;
  isImage: boolean;
}

export function AttachFileModal({
  isOpen,
  onClose,
  hubId,
  pageId,
  onUploaded,
}: AttachFileModalProps) {
  const api = useApi();
  const [chosen, setChosen] = useState<ChosenFile | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  function reset() {
    setChosen(null);
    setError("");
    if (inputRef.current) inputRef.current.value = "";
  }

  function handleClose() {
    if (uploading) return;
    reset();
    onClose();
  }

  function handleFileChosen(e: React.ChangeEvent<HTMLInputElement>) {
    setError("");
    const file = e.target.files?.[0] ?? null;
    if (!file) {
      setChosen(null);
      return;
    }
    const check = checkFile(file);
    if (!check.ok) {
      setChosen(null);
      setError(check.reason);
      return;
    }
    setChosen({ file, isImage: check.isImage });
  }

  async function handleUpload() {
    if (!api || !chosen || uploading) return;
    setUploading(true);
    setError("");
    try {
      const attachment = await api.attachments.upload(hubId, pageId, chosen.file);
      onUploaded(attachment);
      reset();
      onClose();
    } catch (err) {
      setError(describeError(err, "Failed to upload file"));
    } finally {
      setUploading(false);
    }
  }

  return (
    <Modal isOpen={isOpen} onClose={handleClose} title="Attach File">
      <div className="space-y-4">
        <ErrorBanner message={error} />

        <input
          ref={inputRef}
          type="file"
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
            {!uploading && (
              <button
                onClick={reset}
                className="rounded-lg p-1.5 text-[#737686] hover:bg-[#EAEDFF] transition-colors"
                title="Remove"
              >
                <Icon name="close" />
              </button>
            )}
          </div>
        ) : (
          <button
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

        <div className="flex items-center gap-3 pt-2">
          <Button
            onClick={handleUpload}
            disabled={!chosen || uploading}
            className="flex-1"
          >
            {uploading ? (
              <span className="flex items-center justify-center gap-2">
                <Spinner className="h-4 w-4 border-white" />
                Uploading...
              </span>
            ) : (
              <span className="flex items-center justify-center gap-2">
                <Icon name="upload" />
                Upload &amp; Insert
              </span>
            )}
          </Button>
          <Button
            variant="secondary"
            onClick={handleClose}
            disabled={uploading}
          >
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}
