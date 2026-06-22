"use client";

import { useEffect } from "react";
import { downloadAttachment } from "@/lib/api";
import { triggerBlobDownload } from "@/lib/utils";

interface UseAttachmentClicksArgs {
  containerRef: React.RefObject<HTMLElement | null>;
  hubId?: string | null;
  pageId?: string | null;
  token?: string | null;
  ready?: boolean;
}

export function useAttachmentClicks({
  containerRef,
  hubId,
  pageId,
  token,
  ready = true,
}: UseAttachmentClicksArgs) {
  useEffect(() => {
    if (!ready || !hubId || !pageId || !token) return;

    const container = containerRef.current;
    if (!container) return;

    const handler = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      const anchor = target.closest("a") as HTMLAnchorElement | null;
      if (!anchor) return;

      const id = anchor.getAttribute("data-attachment-id");
      if (!id) return;

      e.preventDefault();

      const filename =
        anchor.getAttribute("download") ||
        anchor.textContent?.trim() ||
        "download";

      downloadAttachment(hubId, pageId, id, token)
        .then((blob) => triggerBlobDownload(blob, filename))
        .catch((err) => console.error("Failed to download attachment:", err));
    };

    container.addEventListener("click", handler, true);
    return () => container.removeEventListener("click", handler, true);
  }, [containerRef, hubId, pageId, token, ready]);
}
