"use client";

import { useState } from "react";
import Link from "next/link";
import { describeError, type ChatSource } from "@/lib/api";
import { useAttachmentDownload } from "@/components/attachments";
import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";

/** The source's number, as the answer names it; nothing for an answer stored before answers named passages. */
function SourceNumber({ number }: { number?: number | null }) {
  if (number == null) return null;
  return <span className="font-semibold">{number}</span>;
}

function buildTextFragment(content: string): string {
  const raw = content.slice(0, 100).trim();
  if (!raw) return "";
  const lastSpace = raw.lastIndexOf(" ");
  const snippet = lastSpace > 50 ? raw.slice(0, lastSpace) : raw;
  return `#:~:text=${encodeURIComponent(snippet)}`;
}

function AttachmentSourceChip({ source }: { source: ChatSource & { attachment_id: string } }) {
  const download = useAttachmentDownload();
  const [error, setError] = useState("");

  const handleClick = () => {
    setError("");
    download(source.hub_id, source.page_id, source.attachment_id, source.title).catch((err) => {
      setError(describeError(err, "Failed to download attachment"));
    });
  };

  return (
    <button
      onClick={handleClick}
      title={error || `Download ${source.title}`}
      className={cn(
        "inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors cursor-pointer",
        error
          ? "bg-[#FEF2F2] hover:bg-[#FEE2E2] text-[#B91C1C]"
          : "bg-[#F1F4FF] hover:bg-[#E2E8F0] text-[#2563EB]"
      )}
    >
      <Icon name={error ? "error" : "attach_file"} className="text-[13px]" />
      <SourceNumber number={source.number} /> {source.title}
    </button>
  );
}

/**
 * The sources an answer named, each with its number: page links, and attachment chips that download through the
 * Attachment module. Two passages of one attachment or page are two sources.
 */
export function SourceLinks({ sources }: { sources: ChatSource[] | null }) {
  if (!sources || sources.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-2 mt-3">
      {sources.map((source) => {
        if (source.source_type === "attachment" && source.attachment_id) {
          return (
            <AttachmentSourceChip
              key={`attachment-${source.chunk_id}`}
              source={{ ...source, attachment_id: source.attachment_id }}
            />
          );
        }
        return (
          <Link
            key={`page-${source.page_id}-${source.chunk_id}`}
            href={`/hubs/${source.hub_id}/pages/${source.page_id}${buildTextFragment(source.content)}`}
            className="inline-flex items-center gap-1.5 bg-[#F1F4FF] hover:bg-[#E2E8F0] text-[#2563EB] text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors"
          >
            <Icon name="description" className="text-[13px]" />
            <SourceNumber number={source.number} /> {source.title}
          </Link>
        );
      })}
    </div>
  );
}
