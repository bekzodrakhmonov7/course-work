"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { FormModal } from "@/components/ui/form-modal";
import { Modal } from "@/components/ui/modal";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useApi } from "@/components/auth-provider";
import { useResource } from "@/components/ui/use-resource";
import type { AttachmentPublic } from "@/lib/api";
import { attachmentTypeOf, foldedName } from "@/lib/attachment-types";
import { checkFile, formatSize } from "./allow-list";

interface AttachFileModalProps {
  onClose: () => void;
  hubId: string;
  pageId: string;
  /** The attachments the content being edited already shows or links: a new version of one is not inserted. */
  shownOrLinked: ReadonlySet<string>;
  onUploaded: (attachment: AttachmentPublic) => void;
}

interface ChosenFile {
  file: File;
  isImage: boolean;
}

/**
 * Picks, checks and uploads one file. Mount only while open.
 *
 * A file whose name the page already has becomes the next attachment version
 * of that attachment: the dialog says so once the file is picked, and after
 * the upload it stays open to say which version was created. When the content
 * already shows or links that attachment, the button says "Upload": the
 * reference there shows the new version, and nothing is inserted.
 */
export function AttachFileModal({
  onClose,
  hubId,
  pageId,
  shownOrLinked,
  onUploaded,
}: AttachFileModalProps) {
  const api = useApi();
  const [chosen, setChosen] = useState<ChosenFile | null>(null);
  // Allow-list verdict for the picked file; a field error, not a submit error.
  const [pickError, setPickError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  // The page's attachments, to tell a new version from a new attachment. Only to say what will happen:
  // the server decides, and says afterwards what did.
  const onPage = useResource((client) => client.attachments.list(hubId, pageId), [hubId, pageId], {
    fallback: "Could not load the attachments",
  });
  // The upload that made a new version of an attachment, said once the form is done.
  const newVersion = useRef<AttachmentPublic | null>(null);
  const [created, setCreated] = useState<AttachmentPublic | null>(null);

  const sameName =
    chosen && onPage.status === "ready"
      ? onPage.data.find((a) => foldedName(a.filename) === foldedName(chosen.file.name))
      : undefined;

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
    // The answer counts every version, so the count is the number of the version this upload created.
    if (attachment.version_count > 1) newVersion.current = attachment;
    onUploaded(attachment);
  }

  /** Close, unless the upload just made a new version: then say which, and close when told. */
  function closeOrSayWhichVersion() {
    if (newVersion.current) setCreated(newVersion.current);
    else onClose();
  }

  if (created) {
    return (
      <Modal title="Attach File" isOpen onClose={onClose}>
        <div className="space-y-4">
          <p className="text-sm text-[#0B1C30]">
            Uploaded as version {created.version_count} of {created.filename}.
          </p>
          <Button type="button" onClick={onClose} className="w-full">
            Done
          </Button>
        </div>
      </Modal>
    );
  }

  return (
    <FormModal
      title="Attach File"
      isOpen
      onClose={closeOrSayWhichVersion}
      onSubmit={upload}
      submitLabel={sameName && shownOrLinked.has(sameName.id) ? "Upload" : "Upload & Insert"}
      pendingLabel="Uploading..."
      submitIcon="upload"
      disabled={!api || !chosen}
      errorFallback="Failed to upload file"
    >
      <ErrorBanner message={pickError} />
      {/* Without the page's attachments the dialog cannot tell a new version; the upload still can. */}
      <ErrorBanner message={onPage.status === "error" ? onPage.error.message : ""} />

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
        </button>
      )}

      {sameName && (
        <p className="rounded-lg bg-[#DBE1FF] px-3 py-2 text-[13px] text-[#434655]">
          This file will become version {sameName.version_count + 1} of {sameName.filename}.
        </p>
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
