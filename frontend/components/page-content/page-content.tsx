"use client";

import { useMemo, type ReactNode } from "react";
import { useAttachments } from "@/components/attachments";
import type { AttachmentPublic } from "@/lib/api";
import { renderPageHtml, type TocEntry } from "./render-page-html";

export interface PageContentProps {
  /** Stored page HTML of the version being shown (latest or a viewed one). */
  html: string;
  hubId: string;
  pageId: string;
  /** The attachments the page owns; references to anything else render as unavailable. */
  attachments: readonly AttachmentPublic[];
  /** The header the reader puts above the body: title, meta row, version banner. */
  children?: ReactNode;
  /** What the reader puts below the body: the page's attachments. */
  belowBody?: ReactNode;
}

/**
 * The reader's main area: the page body with working heading anchors and the
 * table of contents beside it. Sanitising, heading ids and attachment
 * references are handled here; the caller only passes stored HTML.
 */
export function PageContent({ html, hubId, pageId, attachments, children, belowBody }: PageContentProps) {
  const rendered = useMemo(() => renderPageHtml(html), [html]);
  // Attachment references in the body: images, downloads, unavailable
  // marks. The hook watches the container, so a new version needs no signal.
  const contentRef = useAttachments({ hubId, pageId, attachments });

  return (
    <main className="flex flex-1 overflow-hidden">
      <article className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-5xl px-10 py-8">
          {children}

          <hr className="border-[#C3C6D7] mb-4" />

          <div ref={contentRef} className="prose-content">
            {rendered.html ? (
              <div dangerouslySetInnerHTML={{ __html: rendered.html }} />
            ) : (
              <p className="text-[#737686] italic">No content yet.</p>
            )}
          </div>

          {belowBody}

          <footer className="mt-8 pt-4 border-t border-[#C3C6D7] flex justify-between items-center text-sm text-[#737686]">
            <span>&copy; 2024 Course Work</span>
          </footer>
        </div>
      </article>

      {rendered.toc.length > 0 && <TableOfContents entries={rendered.toc} />}
    </main>
  );
}

function TableOfContents({ entries }: { entries: TocEntry[] }) {
  return (
    <aside className="hidden w-48 shrink-0 border-l border-[#C3C6D7] p-3 xl:block">
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#737686]">On this page</h3>
      <nav className="space-y-1">
        {entries.map((entry) => (
          <a
            key={entry.id}
            href={`#${entry.id}`}
            className="block text-[13px] text-[#737686] hover:text-[#0B1C30] transition-colors"
            style={{ paddingLeft: `${(entry.level - 1) * 12}px` }}
          >
            {entry.text}
          </a>
        ))}
      </nav>
    </aside>
  );
}
