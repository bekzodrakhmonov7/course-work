"use client";

import type { IndexState, IndexStatus } from "@/lib/api";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { parseApiDate, timeAgo } from "@/lib/utils";

/** How each index status reads (GLOSSARY "Index status"). */
const READS: Record<IndexState, string> = {
  queued: "queued",
  indexing: "indexing",
  done: "done",
  failed: "failed",
  skipped: "skipped",
  not_searchable: "not searchable",
};

/**
 * The index status of a version, for editors and hub administrators; nothing when the API served none, as to a viewer.
 * DESIGN.md: a pill in Label SM, Secondary on Surface Container High; a failure in Error on Error Container.
 */
export function IndexStatusPill({ status }: { status?: IndexStatus | null }) {
  if (!status) return null;
  const colours = status.state === "failed" ? "bg-[#FFDAD6] text-[#BA1A1A]" : "bg-[#DCE9FF] text-[#565E74]";
  return (
    <span
      data-testid="index-status"
      title={status.delayed ? "Delayed: the wiki keeps trying" : (status.reason ?? undefined)}
      className={`inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-[12px] font-semibold ${colours}`}
    >
      {READS[status.state]}
    </span>
  );
}

export interface IndexStatusNoteProps {
  status?: IndexStatus | null;
  /** Tries a failed version again; left out for a reader who may not, as in an archived hub. */
  onTryAgain?: () => Promise<void>;
}

/**
 * What follows the pill of a version that is delayed or failed: that the wiki keeps trying, with the time of the save;
 * or the failure's reason, with "Try again". DESIGN.md: Body XS, On Surface Variant; the reason in Error.
 */
export function IndexStatusNote({ status, onTryAgain }: IndexStatusNoteProps) {
  const tryAgain = useAsyncAction(async () => onTryAgain?.(), { fallback: "Could not try again" });
  if (status?.delayed) {
    return (
      <span className="text-[13px] text-[#434655]">
        Delayed: the wiki keeps trying. Saved{" "}
        <time dateTime={status.saved_at} title={parseApiDate(status.saved_at).toLocaleString()}>
          {timeAgo(status.saved_at)}
        </time>
        .
      </span>
    );
  }
  if (status?.state !== "failed") return null;
  return (
    <>
      <span className="text-[13px] text-[#BA1A1A]">{status.reason}</span>
      {onTryAgain && (
        <button
          type="button"
          disabled={tryAgain.pending}
          onClick={() => void tryAgain.run()}
          className="shrink-0 rounded-md px-2 py-0.5 text-[13px] font-medium text-[#2563EB] hover:bg-[#DCE9FF] transition-colors disabled:opacity-60"
        >
          {tryAgain.pending ? "Trying again..." : "Try again"}
        </button>
      )}
      {tryAgain.error && (
        <span role="alert" className="text-[13px] text-[#BA1A1A]">
          {tryAgain.error}
        </span>
      )}
    </>
  );
}
