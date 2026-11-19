"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useApi } from "@/components/auth-provider";
import type { AttachmentPublic } from "@/lib/api";
import { downloadAttachment } from "./download";
import { ATTACHMENT_REF_PREFIX, parseAttachmentRef } from "./ref";
import { createAttachmentResolver, type FoundRef, type ResolvePlan } from "./resolution";

export interface UseAttachmentsOptions {
  hubId?: string | null;
  pageId?: string | null;
  /** The attachments the shown page owns. References to any other id are unavailable. */
  attachments: readonly AttachmentPublic[];
}

/** Coalesces bursts of mutations (every keystroke in the editor) into one scan. */
const SCAN_DELAY_MS = 50;

/**
 * Brings attachment references inside a container to life: image
 * references are fetched with the session and shown from an object URL, file
 * links download through the backend when clicked, and references the page
 * does not own are marked `data-unavailable`. Watches the container itself,
 * so callers never schedule a rescan.
 *
 * An attachment that gains a new current version (its `current_version_number`
 * in `attachments` changes) is fetched again, and every image of it already
 * shown shows the new version.
 *
 * Returns a callback ref to put on the container. A callback ref, not a
 * RefObject, because the container often mounts after the first render
 * (the reader shows a skeleton while loading) and the hook must notice.
 *
 * Inside a Tiptap editor only attributes are ever written: ProseMirror does
 * not read attribute changes back into the document, but it does read text
 * and node replacements.
 */
export function useAttachments({
  hubId,
  pageId,
  attachments,
}: UseAttachmentsOptions): (element: HTMLElement | null) => void {
  const api = useApi();
  const [container, setContainer] = useState<HTMLElement | null>(null);
  const containerRef = useCallback((element: HTMLElement | null) => setContainer(element), []);

  const resolver = useMemo(() => {
    if (!api || !hubId || !pageId) return null;
    return createAttachmentResolver((id) => api.attachments.download(hubId, pageId, id));
  }, [api, hubId, pageId]);

  // The images are held as object URLs; let go of them when the page is left.
  useEffect(() => {
    if (!resolver) return;
    return () => resolver.dispose();
  }, [resolver]);

  // The images shown so far, with the attachment each shows: once shown, its `src` no longer names it.
  const shown = useRef(new Map<HTMLElement, string>());
  // The current version of each attachment as last seen, to tell when one gains a new version.
  const versions = useRef(new Map<string, number | null>());

  const attachmentsKey = attachments.map((a) => `${a.id}:${a.current_version_number}`).join("\n");

  useLayoutEffect(() => {
    if (!container || !api || !hubId || !pageId || !resolver) return;
    const root: HTMLElement = container;

    const byId = new Map(attachments.map((a) => [a.id, a]));
    const knownIds = new Set(byId.keys());
    for (const { id, current_version_number: version } of attachments) {
      const seen = versions.current.get(id);
      if (seen !== undefined && seen !== version) resolver.forget(id);
      versions.current.set(id, version);
    }
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    function scan() {
      if (cancelled) return;
      const found = findRefs(root, shown.current);
      if (found.length === 0) return;
      const plan = resolver!.plan(
        found.map(({ id, kind }) => ({ id, kind })),
        knownIds
      );
      applyPlan(found, plan, byId, shown.current);
      if (plan.fetch.length > 0) {
        void resolver!.fetch(plan.fetch).then(() => {
          if (!cancelled) scan();
        });
      }
    }

    function schedule() {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        scan();
      }, SCAN_DELAY_MS);
    }

    const observer = new MutationObserver(schedule);
    observer.observe(root, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["src", "href"],
    });

    const onClick = (event: MouseEvent) => {
      const anchor = (event.target as HTMLElement | null)?.closest?.("a") ?? null;
      if (!anchor) return;
      const id = parseAttachmentRef(anchor.getAttribute("href"));
      if (!id) return;
      // Stop the browser (protocol handler) and Tiptap (window.open) alike.
      event.preventDefault();
      event.stopPropagation();
      if (anchor.hasAttribute("data-unavailable")) return;
      const filename = byId.get(id)?.filename || anchor.textContent?.trim() || "download";
      downloadAttachment(api, hubId, pageId, id, filename).catch((err) => {
        console.error("Failed to download attachment:", id, err);
      });
    };
    root.addEventListener("click", onClick, true);

    scan();

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      observer.disconnect();
      root.removeEventListener("click", onClick, true);
    };
    // attachmentsKey stands in for `attachments` so a new array with the same ids is a no-op.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [container, api, hubId, pageId, resolver, attachmentsKey]);

  return containerRef;
}

interface FoundElement extends FoundRef {
  el: HTMLElement;
}

/** The attachment references in the container: those whose attribute names them, and the images shown. */
function findRefs(container: HTMLElement, shown: Map<HTMLElement, string>): FoundElement[] {
  const els = container.querySelectorAll<HTMLElement>(
    `img[src^="${ATTACHMENT_REF_PREFIX}"], a[href^="${ATTACHMENT_REF_PREFIX}"]`
  );
  const found: FoundElement[] = [];
  for (const el of Array.from(els)) {
    const kind = el.tagName.toLowerCase() === "img" ? "image" : "link";
    const id = parseAttachmentRef(el.getAttribute(kind === "image" ? "src" : "href"));
    if (id) found.push({ el, id, kind });
  }
  for (const [el, id] of shown) {
    if (!container.contains(el)) shown.delete(el);
    else if (!parseAttachmentRef(el.getAttribute("src"))) found.push({ el, id, kind: "image" });
  }
  return found;
}

function applyPlan(
  found: FoundElement[],
  plan: ResolvePlan,
  byId: Map<string, AttachmentPublic>,
  shown: Map<HTMLElement, string>
) {
  const urlById = new Map(plan.setSrc.map((s) => [s.id, s.url]));
  // By kind as well as id: an image reference can be unavailable while a file
  // link to the same attachment is not (an attachment that is not an image).
  const unavailable = new Set(plan.unavailable.map((u) => `${u.kind}:${u.id}`));

  for (const { el, id, kind } of found) {
    if (unavailable.has(`${kind}:${id}`)) {
      markUnavailable(el, kind);
      continue;
    }
    // Known again (for example, uploaded after the reference was inserted).
    if (el.hasAttribute("data-unavailable")) clearUnavailable(el, kind, byId.get(id));

    if (kind === "image") {
      const url = urlById.get(id);
      if (url) {
        showImage(el, url, byId.get(id));
        shown.set(el, id);
      }
    }
  }
}

function showImage(img: HTMLElement, url: string, meta: AttachmentPublic | undefined) {
  img.setAttribute("src", url);
  img.setAttribute("loading", "lazy");
  if (meta) {
    if (!img.getAttribute("alt")) img.setAttribute("alt", meta.filename);
    if (!img.getAttribute("title")) img.setAttribute("title", meta.filename);
  }
}

const UNAVAILABLE_TEXT = "Attachment unavailable";

function markUnavailable(el: HTMLElement, kind: FoundRef["kind"]) {
  if (el.getAttribute("data-unavailable") === "true") return;
  el.setAttribute("data-unavailable", "true");
  if (kind === "image") {
    // Keep `src` as the reference so the element stays discoverable and can recover.
    el.setAttribute("alt", UNAVAILABLE_TEXT);
  }
  el.setAttribute("title", UNAVAILABLE_TEXT);
}

function clearUnavailable(el: HTMLElement, kind: FoundRef["kind"], meta: AttachmentPublic | undefined) {
  el.removeAttribute("data-unavailable");
  if (el.getAttribute("title") === UNAVAILABLE_TEXT) el.removeAttribute("title");
  if (kind === "image" && el.getAttribute("alt") === UNAVAILABLE_TEXT) {
    if (meta) el.setAttribute("alt", meta.filename);
    else el.removeAttribute("alt");
  }
}
