"use client";

import { useLayoutEffect, useRef } from "react";
import {
  ApiRequestError,
  getAttachmentSignedUrl,
  type AttachmentPublic,
} from "@/lib/api";

export const ATTACHMENT_PREFIX = "attachment:";

interface UseResolveAttachmentsArgs {
  containerRef: React.RefObject<HTMLElement | null>;
  hubId?: string | null;
  pageId?: string | null;
  token?: string | null;
  attachments: AttachmentPublic[];
  revision?: number;
}

interface CachedUrl {
  url: string;
  fetchedAt: number;
}

const URL_TTL_MS = 10 * 60 * 1000;

export function useResolveAttachments({
  containerRef,
  hubId,
  pageId,
  token,
  attachments,
  revision,
}: UseResolveAttachmentsArgs) {
  const cacheRef = useRef<Map<string, CachedUrl>>(new Map());
  const failedIdsRef = useRef<Set<string>>(new Set());
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useLayoutEffect(() => {
    const container = containerRef.current;
    if (!container || !hubId || !pageId || !token) return;

    const _hubId = hubId;
    const _pageId = pageId;
    const _token = token;
    const byId = new Map(attachments.map((a) => [a.id, a]));
    const cache = cacheRef.current;
    const failedIds = failedIdsRef.current;

    function resolve() {
      if (!container) return;
      const els = Array.from(
        container.querySelectorAll<HTMLElement>(
          `img[src^="${ATTACHMENT_PREFIX}"], a[href^="${ATTACHMENT_PREFIX}"]`
        )
      );
      if (els.length === 0) return;

      const now = Date.now();
      const idsToFetch = new Set<string>();
      const plan: { el: HTMLElement; id: string; isImg: boolean }[] = [];

      for (const el of els) {
        const isImg = el.tagName.toLowerCase() === "img";
        const raw = el.getAttribute(isImg ? "src" : "href") || "";
        if (!raw.startsWith(ATTACHMENT_PREFIX)) continue;
        const id = raw.slice(ATTACHMENT_PREFIX.length);
        if (!id) continue;

        if (failedIds.has(id)) {
          applyUnavailable(el, isImg);
          continue;
        }

        const cached = cache.get(id);
        if (cached && now - cached.fetchedAt < URL_TTL_MS) {
          applyResolvedUrl(el, isImg, cached.url, byId.get(id));
        } else {
          idsToFetch.add(id);
          plan.push({ el, id, isImg });
        }
      }

      if (idsToFetch.size === 0) return;

      Promise.all(
        Array.from(idsToFetch).map(async (id) => {
          try {
            const res = await getAttachmentSignedUrl(_hubId, _pageId, id, _token);
            return [id, res.url] as const;
          } catch (err) {
            if (err instanceof ApiRequestError && err.status === 404) {
              failedIds.add(id);
            }
            console.error("Failed to resolve attachment signed URL:", id, err);
            return null;
          }
        })
      ).then((entries) => {
        for (const entry of entries) {
          if (!entry) continue;
          const [id, url] = entry;
          cache.set(id, { url, fetchedAt: Date.now() });
        }
        for (const { el, id, isImg } of plan) {
          if (failedIds.has(id)) {
            applyUnavailable(el, isImg);
            continue;
          }
          const cached = cache.get(id);
          if (!cached) continue;
          const stillPlaceholder = (el.getAttribute(isImg ? "src" : "href") || "").startsWith(
            ATTACHMENT_PREFIX
          );
          if (!stillPlaceholder) continue;
          applyResolvedUrl(el, isImg, cached.url, byId.get(id));
        }
      });
    }

    // Debounce so rapid revision bumps (e.g. every keystroke in Tiptap)
    // don't trigger a DOM scan on each one.
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(resolve, 200);

    return () => {
      if (debounceRef.current) {
        clearTimeout(debounceRef.current);
        debounceRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [containerRef, hubId, pageId, token, attachments, revision]);
}

function applyResolvedUrl(
  el: HTMLElement,
  isImg: boolean,
  url: string,
  meta: AttachmentPublic | undefined
) {
  if (isImg) {
    el.setAttribute("src", url);
    el.setAttribute("loading", "lazy");
    el.removeAttribute("data-unavailable");
    if (meta) {
      if (!el.getAttribute("alt")) el.setAttribute("alt", meta.filename);
      if (!el.getAttribute("title")) el.setAttribute("title", meta.filename);
    }
  } else {
    // Replace href with a no-op so the browser doesn't try to open
    // attachment: as an external protocol (xdg-open).
    el.setAttribute("href", "javascript:void(0)");
    el.removeAttribute("data-unavailable");
    if (meta) {
      el.setAttribute("data-attachment-id", meta.id);
      el.setAttribute("download", meta.filename);
      if (!el.getAttribute("title")) {
        el.setAttribute("title", `Download ${meta.filename}`);
      }
    }
  }
}

function applyUnavailable(el: HTMLElement, isImg: boolean) {
  if (isImg) {
    el.setAttribute("src", "");
    el.setAttribute("alt", "Attachment unavailable");
    el.setAttribute("data-unavailable", "true");
  } else {
    el.setAttribute("href", "javascript:void(0)");
    el.textContent = "Attachment unavailable";
    el.setAttribute("data-unavailable", "true");
  }
}
