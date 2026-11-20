"use client";

import { useId, useState, type ReactNode } from "react";
import type { ChatSource } from "@/lib/api";

/**
 * A small popover over a source, shown while it is pointed at or has keyboard focus: the version its passage came
 * from, when known, and the passage's text as it was given to the answering model. One for the source under an
 * answer and its passage number in the text. A source whose page or attachment is deleted says so under its text.
 */
export function SourcePopover({ source, children }: { source: ChatSource; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const show = () => setOpen(true);
  const hide = () => setOpen(false);

  return (
    <span
      className="relative inline-flex"
      aria-describedby={open ? id : undefined}
      onMouseEnter={show}
      onMouseLeave={hide}
      onFocus={show}
      onBlur={hide}
    >
      {children}
      {open && (
        <span
          id={id}
          role="tooltip"
          className="absolute left-0 top-full z-20 mt-1 block w-72 max-h-60 overflow-auto rounded-lg border border-[#C3C6D7] bg-white p-3 text-left text-xs font-normal leading-relaxed text-[#434655] shadow-lg whitespace-pre-line"
        >
          {source.version != null && (
            <span className="mb-1 block font-semibold text-[#0B1C30]">Version {source.version}</span>
          )}
          <span className="block">{source.content}</span>
          {source.gone && (
            <span className="mt-1 block font-semibold text-[#565E74]">
              {source.gone === "page" ? "Page deleted" : "Attachment deleted"}
            </span>
          )}
        </span>
      )}
    </span>
  );
}
