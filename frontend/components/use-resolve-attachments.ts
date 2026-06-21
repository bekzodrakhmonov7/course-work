"use client";

import { useLayoutEffect, useRef } from "react";
import {
  ApiRequestError,
  getAttachmentSignedUrl,
  type AttachmentPublic,
} from "@/lib/api";

export const ATTACHMENT_PREFIX = "attachment:";

interface UseResolveAttachmentsArgs {
  /** Container element whose descendant img/a nodes will be resolved. */
  containerRef: React.RefObject<HTMLElement | null>;
  hubId?: string | null;
  pageId?: string | null;
  token?: string | null;
  attachments: AttachmentPublic[];
  /** Bumps when the rendered DOM content changes (e.g. editor transactions). */
  revision?: number;
}

interface CachedUrl {
  url: string;
  fetchedAt: number;
}

// Slightly under the backend's 15-minute default signed-URL lifetime.
const URL_TTL_MS = 10 * 60 * 1000;

/**
 * The local storage backend returns relative signed-download paths like
 * "/attachments/signed-download?token=...". Such paths must go through the
 * Next.js dev proxy (/api/:path* -> backend) or the browser will hit a 404
 * on the Next.js server. Absolute URLs (Supabase) are returned unchanged.
 */
function toBrowserUrl(url: string): string {
  if (url.startsWith("/") && !url.startsWith("/api/")) {
    return `/api${url}`;
  }
  return url;
}

/**
 * Resolves stable `attachment:<uuid>` placeholders (in img[src] / a[href])
 * to fresh short-lived signed download URLs. Used by both the wiki reader
 * and the Tiptap editor so persisted page HTML never embeds expiring URLs.
 *
 * 404 responses are treated as definitive "unavailable on this page" and the
 * element is replaced with a styled placeholder; other errors are retried.
 */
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

  useLayoutEffect(() => {
    const container = containerRef.current;
    if (!container || !hubId || !pageId || !token) return;

    const selector = `img[src^="${ATTACHMENT_PREFIX}"], a[href^="${ATTACHMENT_PREFIX}"]`;
    const els = Array.from(
      container.querySelectorAll<HTMLElement>(selector)
    );
    if (els.length === 0) return;

    const byId = new Map(attachments.map((a) => [a.id, a]));
    const cache = cacheRef.current;
    const failedIds = failedIdsRef.current;
    const now = Date.now();

    // Collect unique attachment ids that still need a (fresh) signed URL.
    const idsToFetch = new Set<string>();
    const plan: { el: HTMLElement; id: string; isImg: boolean }[] = [];

    for (const el of els) {
      const isImg = el.tagName.toLowerCase() === "img";
      const raw = el.getAttribute(isImg ? "src" : "href") || "";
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
      }
      plan.push({ el, id, isImg });
    }

    if (idsToFetch.size === 0) return;
    let cancelled = false;

    (async () => {
      const entries = await Promise.all(
        Array.from(idsToFetch).map(async (id) => {
          try {
            const res = await getAttachmentSignedUrl(hubId, pageId, id, token);
            return [id, res.url] as const;
          } catch (err) {
            if (err instanceof ApiRequestError && err.status === 404) {
              failedIds.add(id);
            }
            console.error("Failed to resolve attachment signed URL:", id, err);
            return null;
          }
        })
      );
      if (cancelled) return;
      for (const entry of entries) {
        if (!entry) continue;
        const [id, url] = entry;
        cache.set(id, { url: toBrowserUrl(url), fetchedAt: Date.now() });
      }
      for (const { el, id, isImg } of plan) {
        if (failedIds.has(id)) {
          applyUnavailable(el, isImg);
          continue;
        }
        const cached = cache.get(id);
        if (!cached) continue;
        const stillPlaceholder =
          (el.getAttribute(isImg ? "src" : "href") || "").startsWith(
            ATTACHMENT_PREFIX
          );
        if (!stillPlaceholder) continue;
        applyResolvedUrl(el, isImg, cached.url, byId.get(id));
      }
    })();

    return () => {
      cancelled = true;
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
    el.setAttribute("href", url);
    el.removeAttribute("data-unavailable");
    if (meta) {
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
    el.removeAttribute("href");
    el.textContent = "Attachment unavailable";
    el.setAttribute("data-unavailable", "true");
  }
}
