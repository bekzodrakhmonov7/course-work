"use client";

import { useEffect } from "react";
import { useApi } from "@/components/auth-provider";
import { triggerBlobDownload } from "@/lib/utils";

interface UseAttachmentClicksArgs {
  containerRef: React.RefObject<HTMLElement | null>;
  hubId?: string | null;
  pageId?: string | null;
  ready?: boolean;
}

export function useAttachmentClicks({
  containerRef,
  hubId,
  pageId,
  ready = true,
}: UseAttachmentClicksArgs) {
  const api = useApi();
  useEffect(() => {
    if (!ready || !hubId || !pageId || !api) return;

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

      api.attachments
        .download(hubId, pageId, id)
        .then((blob) => triggerBlobDownload(blob, filename))
        .catch((err) => console.error("Failed to download attachment:", err));
    };

    container.addEventListener("click", handler, true);
    return () => container.removeEventListener("click", handler, true);
  }, [containerRef, hubId, pageId, api, ready]);
}
