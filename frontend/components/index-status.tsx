"use client";

import { useEffect } from "react";
import type { IndexStatus, IndexStatusPublic, ScanFragment } from "@/lib/api";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { parseApiDate, timeAgo } from "@/lib/utils";

/** How often a page is read again while an index status shown on it is still moving, so it follows the worker. */
export const INDEX_STATUS_CHECK_MS = 5_000;

/** Whether the worker may still change this status on its own: queued or indexing, delayed ones too. */
export const isMoving = (status?: IndexStatusPublic | null) =>
  status?.state === "queued" || status?.state === "indexing";

/** Calls `reload` every `INDEX_STATUS_CHECK_MS` while `moving`, so a shown index status follows the worker. */
export function useFollowIndexing(moving: boolean, reload: () => Promise<void>) {
  useEffect(() => {
    if (!moving) return;
    const timer = setInterval(() => void reload(), INDEX_STATUS_CHECK_MS);
    return () => clearInterval(timer);
  }, [moving, reload]);
}

/** How each index status reads (GLOSSARY "Index status"). */
const READS: Record<IndexStatus, string> = {
  queued: "queued",
  indexing: "indexing",
  done: "done",
  failed: "failed",
  held: "held by the scan",
  rejected: "rejected",
  skipped: "skipped",
  not_searchable: "not searchable",
};

/** The states a version is in because something is wrong with it, which read in Error. */
const WRONG: IndexStatus[] = ["failed", "held", "rejected"];

/**
 * The index status of a version, for editors and hub administrators; nothing when the API served none, as to a viewer.
 * DESIGN.md: a pill in Label SM, Secondary on Surface Container High; failed, held and rejected in Error on Error
 * Container.
 */
export function IndexStatusPill({ status }: { status?: IndexStatusPublic | null }) {
  if (!status) return null;
  const colours = WRONG.includes(status.state) ? "bg-[#FFDAD6] text-[#BA1A1A]" : "bg-[#DCE9FF] text-[#565E74]";
  return (
    <span
      data-testid="index-status"
      title={status.delayed ? "Delayed: the wiki keeps trying" : (status.reason ?? status.note ?? undefined)}
      className={`inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-[12px] font-semibold ${colours}`}
    >
      {READS[status.state]}
    </span>
  );
}

export interface IndexStatusNoteProps {
  status?: IndexStatusPublic | null;
  /** Tries a failed version again; left out for a reader who may not, as in an archived hub. */
  onTryAgain?: () => Promise<void>;
}

/**
 * What follows the pill of a version that is delayed, failed or held: that the wiki keeps trying, with the time of the
 * save; the failure's reason, with "Try again";
 * or the fragments the content scan matched. DESIGN.md: Body XS, On Surface Variant; the reason and the fragments in
 * Error.
 */
export function IndexStatusNote({ status, onTryAgain }: IndexStatusNoteProps) {
  const tryAgain = useAsyncAction(async () => onTryAgain?.(), { fallback: "Could not try again" });
  if (status?.state === "held") {
    return (
      <span className="text-[13px] text-[#434655]">
        It matched{" "}
        {status.fragments.map((f, i) => (
          <span key={i}>
            {i > 0 && ", "}
            <mark className="rounded bg-[#FFDAD6] px-0.5 text-[#BA1A1A]">{f.fragment}</mark>
          </span>
        ))}
        . A hub administrator approves or rejects it; a new version without it needs nobody.
      </span>
    );
  }
  if (status?.delayed) {
    return (
      <span className="text-[13px] text-[#434655]">
        Delayed: the wiki keeps trying.{" "}
        Saved{" "}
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

/**
 * The passage a fragment of the content scan stood in, with the fragment marked. DESIGN.md: Body XS, On Surface
 * Variant; the fragment in Error on Error Container.
 */
export function ScanFragmentInContext({ fragment }: { fragment: ScanFragment }) {
  const at = fragment.passage.indexOf(fragment.fragment);
  const before = at < 0 ? fragment.passage : fragment.passage.slice(0, at);
  const after = at < 0 ? "" : fragment.passage.slice(at + fragment.fragment.length);
  return (
    <blockquote className="border-l-2 border-[#C3C6D7] pl-2 text-[13px] text-[#434655]">
      {before}
      {at >= 0 && <mark className="rounded bg-[#FFDAD6] px-0.5 text-[#BA1A1A]">{fragment.fragment}</mark>}
      {after}
    </blockquote>
  );
}
