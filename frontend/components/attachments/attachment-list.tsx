"use client";

import { useState, type ReactNode } from "react";
import { useApi } from "@/components/auth-provider";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import { ApiError, type AttachmentPublic, type AttachmentVersionPublic } from "@/lib/api";
import { parseApiDate, timeAgo } from "@/lib/utils";
import { formatSize } from "./allow-list";
import { downloadAttachment, downloadAttachmentVersion } from "./download";

export interface AttachmentListProps {
  hubId: string;
  pageId: string;
  /** What an entry shows beside its name, for some readers only (such as "not searchable"). */
  mark?: (attachment: AttachmentPublic) => ReactNode;
  /**
   * What an entry offers beside its download, for some readers only (such as deleting it). `leaveTheList`
   * takes the entry off the list without asking the server again.
   */
  action?: (attachment: AttachmentPublic, leaveTheList: () => void) => ReactNode;
}

/**
 * The page's attachments, as every member who reads the page sees them: name, size and, when there is more
 * than one, how many attachment versions. Opening an entry lists its versions, newest first, each with a
 * download; the attachment itself downloads through its own route, which serves the current version.
 *
 * DESIGN.md: a card (white, Outline Variant border, lg radius) under a Label SM heading; names and metadata
 * in Body XS, On Surface and Secondary; the current version marked with a Tertiary badge.
 */
export function AttachmentList({ hubId, pageId, mark, action }: AttachmentListProps) {
  const list = useResource((api) => api.attachments.list(hubId, pageId), [hubId, pageId], {
    fallback: "Could not load the attachments",
  });

  return (
    <section aria-labelledby="page-attachments" className="mt-8">
      <h2 id="page-attachments" className="mb-2 text-[12px] font-semibold uppercase tracking-wider text-[#565E74]">
        Attachments
      </h2>
      {list.status === "loading" ? (
        <Spinner />
      ) : list.status === "error" ? (
        <ErrorBanner message={list.error.message} />
      ) : list.data.length === 0 ? (
        <p className="text-[13px] text-[#565E74]">This page has no attachments.</p>
      ) : (
        <ul
          aria-label="Attachments"
          className="divide-y divide-[#D3E4FE] rounded-lg border border-[#C3C6D7] bg-white"
        >
          {list.data.map((attachment) => (
            <AttachmentEntry
              key={attachment.id}
              hubId={hubId}
              pageId={pageId}
              attachment={attachment}
              mark={mark?.(attachment)}
              action={action?.(attachment, () =>
                list.setData((listed) => listed.filter((a) => a.id !== attachment.id))
              )}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

interface EntryProps {
  hubId: string;
  pageId: string;
  attachment: AttachmentPublic;
}

function AttachmentEntry({ hubId, pageId, attachment, mark, action }: EntryProps & { mark: ReactNode; action: ReactNode }) {
  const api = useApi();
  const [open, setOpen] = useState(false);
  const download = useDownload(() => downloadAttachment(requireApi(api), hubId, pageId, attachment.id, attachment.filename));

  return (
    <li>
      <div className="flex items-center gap-2 px-3 py-2">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="flex min-w-0 items-center gap-1 rounded-md px-1 py-0.5 text-left text-[13px] font-medium text-[#0B1C30] hover:bg-[#DCE9FF] transition-colors"
        >
          <span aria-hidden>
            <Icon name={open ? "expand_less" : "expand_more"} className="text-[16px] text-[#565E74]" />
          </span>
          <span className="truncate">{attachment.filename}</span>
        </button>
        {mark}
        <span className="ml-auto shrink-0 text-[13px] text-[#565E74]">
          {formatSize(attachment.file_size)}
          {attachment.version_count > 1 && <> · {attachment.version_count} versions</>}
        </span>
        <DownloadButton label={`Download ${attachment.filename}`} pending={download.pending} onClick={() => void download.run()} />
        {action}
      </div>
      {download.error && <DownloadError message={download.error} />}
      {open && <VersionList hubId={hubId} pageId={pageId} attachment={attachment} />}
    </li>
  );
}

function VersionList({ hubId, pageId, attachment }: EntryProps) {
  const versions = useResource(
    (api) => api.attachments.versions(hubId, pageId, attachment.id),
    [hubId, pageId, attachment.id],
    { fallback: "Could not load the versions" }
  );

  return (
    <div className="border-t border-[#D3E4FE] bg-[#EFF4FF] px-3 py-2">
      {versions.status === "loading" ? (
        <Spinner />
      ) : versions.status === "error" ? (
        <ErrorBanner message={versions.error.message} />
      ) : (
        <ol aria-label={`Versions of ${attachment.filename}`} className="space-y-1">
          {versions.data.map((version) => (
            <VersionEntry
              key={version.version_number}
              hubId={hubId}
              pageId={pageId}
              attachment={attachment}
              version={version}
            />
          ))}
        </ol>
      )}
    </div>
  );
}

function VersionEntry({ hubId, pageId, attachment, version }: EntryProps & { version: AttachmentVersionPublic }) {
  const api = useApi();
  const download = useDownload(() =>
    downloadAttachmentVersion(requireApi(api), hubId, pageId, attachment, version.version_number)
  );

  return (
    <li>
      <div className="flex items-center gap-2 text-[13px] text-[#434655]">
        <span className="font-medium text-[#0B1C30]">Version {version.version_number}</span>
        {version.is_current && (
          <span className="inline-flex items-center rounded-full bg-[#3E3FCC] px-2 py-0.5 text-[12px] font-semibold text-white">
            Current
          </span>
        )}
        <span className="truncate">
          {version.uploaded_by_name ?? "Unknown"} ·{" "}
          <time dateTime={version.created_at} title={parseApiDate(version.created_at).toLocaleString()}>{timeAgo(version.created_at)}</time>
        </span>
        <span className="ml-auto shrink-0 text-[#565E74]">{formatSize(version.file_size)}</span>
        <DownloadButton
          label={`Download version ${version.version_number}`}
          pending={download.pending}
          onClick={() => void download.run()}
        />
      </div>
      {download.error && <DownloadError message={download.error} />}
    </li>
  );
}

/**
 * The mark of an attachment whose attachment type gives no passages, for the readers who see index status.
 * DESIGN.md: a pill in Label SM, Secondary on Surface Container High.
 */
export function NotSearchableMark({ attachment }: { attachment: AttachmentPublic }) {
  if (attachment.is_searchable) return null;
  return (
    <span className="inline-flex shrink-0 items-center rounded-full bg-[#DCE9FF] px-2 py-0.5 text-[12px] font-semibold text-[#565E74]">
      not searchable
    </span>
  );
}

/** One download: pending while it runs, the refusal in its own words when it fails. */
function useDownload(fetchAndSave: () => Promise<void>) {
  return useAsyncAction(fetchAndSave, { fallback: "Could not download the file" });
}

function requireApi<T>(api: T | null): T {
  if (!api) throw new ApiError("Authentication required", 401);
  return api;
}

function DownloadButton({ label, pending, onClick }: { label: string; pending: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={pending}
      onClick={onClick}
      className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-[#565E74] hover:bg-[#DCE9FF] hover:text-[#2563EB] transition-colors disabled:opacity-60"
    >
      <Icon name="download" className="text-[20px]" />
    </button>
  );
}

function DownloadError({ message }: { message: string }) {
  return (
    <p role="alert" className="px-3 pb-2 text-[13px] text-[#BA1A1A]">
      {message}
    </p>
  );
}
