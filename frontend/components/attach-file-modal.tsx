"use client";

import { useRef, useState } from "react";
import { Modal } from "@/components/ui/modal";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { uploadAttachment, type AttachmentPublic } from "@/lib/api";

// Mirrors the backend allow-list in course_work/routers/attachments.py.
const ALLOWED_IMAGE_TYPES = [
  "image/png",
  "image/jpeg",
  "image/gif",
  "image/webp",
  "image/svg+xml",
];
const ALLOWED_DOC_TYPES = [
  "text/plain",
  "text/markdown",
  "text/csv",
  "text/html",
  "application/json",
  "application/x-yaml",
  "application/pdf",
  "application/msword",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "application/rtf",
];
const ALLOWED_TYPES = new Set([...ALLOWED_IMAGE_TYPES, ...ALLOWED_DOC_TYPES]);
const MAX_IMAGE_SIZE = 10 * 1024 * 1024;
const MAX_DOC_SIZE = 50 * 1024 * 1024;

const EXT_TO_TYPE: Record<string, string> = {
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  gif: "image/gif",
  webp: "image/webp",
  svg: "image/svg+xml",
  txt: "text/plain",
  md: "text/markdown",
  csv: "text/csv",
  html: "text/html",
  htm: "text/html",
  json: "application/json",
  yaml: "application/x-yaml",
  yml: "application/x-yaml",
  pdf: "application/pdf",
  doc: "application/msword",
  docx:
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  pptx:
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  xlsx:
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  rtf: "application/rtf",
};

function inferContentType(file: File): string {
  if (file.type) return file.type.toLowerCase();
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  return EXT_TO_TYPE[ext] ?? "";
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

interface AttachFileModalProps {
  isOpen: boolean;
  onClose: () => void;
  hubId: string;
  pageId: string;
  token: string;
  onUploaded: (attachment: AttachmentPublic) => void;
}

export function AttachFileModal({
  isOpen,
  onClose,
  hubId,
  pageId,
  token,
  onUploaded,
}: AttachFileModalProps) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  function reset() {
    setFile(null);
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
    const chosen = e.target.files?.[0] ?? null;
    if (!chosen) {
      setFile(null);
      return;
    }
    const contentType = inferContentType(chosen);
    if (!contentType || !ALLOWED_TYPES.has(contentType)) {
      setFile(null);
      setError(
        "Unsupported file type. Allowed: images (png, jpeg, gif, webp, svg) and common documents (pdf, docx, xlsx, pptx, txt, md, csv, json, yaml, rtf, html)."
      );
      return;
    }
    const isImage = contentType.startsWith("image/");
    const max = isImage ? MAX_IMAGE_SIZE : MAX_DOC_SIZE;
    if (chosen.size > max) {
      setFile(null);
      setError(
        `File too large (${formatSize(chosen.size)}). Maximum for this type is ${formatSize(max)}.`
      );
      return;
    }
    setFile(chosen);
  }

  async function handleUpload() {
    if (!file || uploading) return;
    setUploading(true);
    setError("");
    try {
      const attachment = await uploadAttachment(hubId, pageId, file, token);
      onUploaded(attachment);
      reset();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload file");
    } finally {
      setUploading(false);
    }
  }

  const isImage = file ? inferContentType(file).startsWith("image/") : false;

  return (
    <Modal isOpen={isOpen} onClose={handleClose} title="Attach File">
      <div className="space-y-4">
        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-sm text-[#BA1A1A] flex items-start gap-2">
            <Icon name="error" className="text-[18px] shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        <input
          ref={inputRef}
          type="file"
          className="hidden"
          onChange={handleFileChosen}
        />

        {file ? (
          <div className="flex items-center gap-3 rounded-lg border border-[#C3C6D7] bg-[#F8F9FF] p-2.5">
            <Icon
              name={isImage ? "image" : "description"}
              className="text-[20px] text-[#2563EB] shrink-0"
            />
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-[#0B1C30] truncate">
                {file.name}
              </p>
              <p className="text-xs text-[#737686]">{formatSize(file.size)}</p>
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
            disabled={!file || uploading}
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
