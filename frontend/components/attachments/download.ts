"use client";

import { useCallback } from "react";
import { useApi } from "@/components/auth-provider";
import { ApiError, type ApiClient } from "@/lib/api";

/** Hands the browser a blob as a file download. */
export function triggerBlobDownload(blob: Blob, filename: string): void {
  const blobUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(blobUrl);
}

/**
 * Downloads one attachment through the backend (never a direct storage URL,
 * so CORS and access checks stay on the server side) and saves it as `filename`.
 */
export async function downloadAttachment(
  api: ApiClient,
  hubId: string,
  pageId: string,
  attachmentId: string,
  filename: string
): Promise<void> {
  const blob = await api.attachments.download(hubId, pageId, attachmentId);
  triggerBlobDownload(blob, filename);
}

/**
 * Downloads one attachment version through the backend and saves it under the name the server gives it,
 * which carries the version's number: "report (version 2).pdf".
 */
export async function downloadAttachmentVersion(
  api: ApiClient,
  hubId: string,
  pageId: string,
  attachment: { id: string; filename: string },
  versionNumber: number
): Promise<void> {
  const blob = await api.attachments.downloadVersion(hubId, pageId, attachment.id, versionNumber);
  triggerBlobDownload(blob, withVersion(attachment.filename, versionNumber));
}

/** The name a version is downloaded under, as the server names it: "report (version 2).pdf". */
export function withVersion(filename: string, versionNumber: number): string {
  const dot = filename.lastIndexOf(".");
  const suffix = ` (version ${versionNumber})`;
  // A name with nothing before its last dot has no extension.
  return dot > 0 ? `${filename.slice(0, dot)}${suffix}${filename.slice(dot)}` : `${filename}${suffix}`;
}

export type DownloadAttachment = (
  hubId: string,
  pageId: string,
  attachmentId: string,
  filename: string
) => Promise<void>;

/** The module's download path for components outside page content (chat sources). */
export function useAttachmentDownload(): DownloadAttachment {
  const api = useApi();
  return useCallback<DownloadAttachment>(
    async (hubId, pageId, attachmentId, filename) => {
      if (!api) throw new ApiError("Authentication required", 401);
      await downloadAttachment(api, hubId, pageId, attachmentId, filename);
    },
    [api]
  );
}
