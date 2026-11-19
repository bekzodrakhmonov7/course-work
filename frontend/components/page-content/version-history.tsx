"use client";

import { useEffect, useRef } from "react";
import { IndexStatusPill } from "@/components/index-status";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import { displayName, timeAgo } from "@/lib/utils";
import type { PageVersionPublic } from "@/lib/api";

export interface VersionHistoryProps {
  /** The number shown on the trigger: the page's latest version. */
  latestNumber: number;
  versions: PageVersionPublic[];
  loading: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  viewing: PageVersionPublic | null;
  onPick: (version: PageVersionPublic) => void;
}

/** The version trigger and its dropdown. Closes itself on a click outside. */
export function VersionHistory({ latestNumber, versions, loading, open, onOpenChange, viewing, onPick }: VersionHistoryProps) {
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function handleClick(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) onOpenChange(false);
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [open, onOpenChange]);

  return (
    <div className="relative" ref={rootRef}>
      <button
        onClick={() => onOpenChange(!open)}
        className="inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-[#F1F4FF] transition-colors"
        aria-haspopup="listbox"
        aria-expanded={open}
      >
        <Icon name="history" className="text-[16px]" />
        <span>v{latestNumber}</span>
        <Icon name="expand_more" className="text-[16px]" />
      </button>

      {open && (
        <div className="absolute right-0 top-full z-20 mt-1 w-64 rounded-xl border border-[#C3C6D7] bg-white shadow-2xl overflow-hidden">
          <div className="px-3 py-1.5 border-b border-[#C3C6D7] bg-[#F8F9FE]">
            <span className="text-xs font-semibold uppercase tracking-wider text-[#737686]">Version history</span>
          </div>
          {loading ? (
            <div className="flex items-center justify-center py-6">
              <Spinner />
            </div>
          ) : (
            <div className="max-h-80 overflow-y-auto py-1" role="listbox">
              {versions.map((v) => {
                const selected = viewing?.id === v.id;
                return (
                  <button
                    key={v.id}
                    role="option"
                    aria-selected={selected}
                    onClick={() => onPick(v)}
                    className={`w-full px-3 py-1.5 text-left hover:bg-[#F1F4FF] transition-colors flex items-center justify-between gap-2 ${
                      selected ? "bg-[#F1F4FF]" : ""
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-medium text-[#0B1C30]">v{v.version_number}</span>
                        {v.is_latest && (
                          <span className="inline-flex items-center rounded-full bg-[#F1F4FF] px-1.5 py-0.5 text-[10px] font-semibold text-[#2563EB] border border-[#C3C6D7]">
                            Latest
                          </span>
                        )}
                        <IndexStatusPill status={v.index_status} />
                      </div>
                      <div className="text-xs text-[#737686] truncate">
                        {displayName(v.created_by)} • {timeAgo(v.created_at)}
                      </div>
                    </div>
                    {selected && <Icon name="check" className="text-[#2563EB] text-[16px] shrink-0" />}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export interface ViewingVersionBannerProps {
  version: PageVersionPublic;
  /** Left out for a reader who may not restore: a viewer, or anyone in an archived hub. */
  onRestore?: () => void;
  onBack: () => void;
  restoring?: boolean;
  error?: string | null;
}

/** Tells the reader an older version is on screen and offers to restore it. */
export function ViewingVersionBanner({ version, onRestore, onBack, restoring = false, error }: ViewingVersionBannerProps) {
  return (
    <div className="mb-4 rounded-lg border border-[#C3C6D7] bg-[#F8F9FE] px-3 py-2">
      <div className="flex items-center justify-between gap-4">
        <div className="text-sm text-[#0B1C30]">
          Viewing version <span className="font-semibold">v{version.version_number}</span> from{" "}
          {timeAgo(version.created_at)} — not the latest.
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {onRestore && (
            <button
              onClick={onRestore}
              disabled={restoring}
              className="inline-flex items-center justify-center rounded-md bg-[#2563EB] px-3 py-1.5 text-sm font-medium text-white hover:bg-[#1D4ED8] active:scale-[0.98] transition-all disabled:opacity-60"
            >
              {restoring ? "Restoring..." : "Restore this version"}
            </button>
          )}
          <button
            onClick={onBack}
            className="inline-flex items-center justify-center rounded-md bg-white border border-[#C3C6D7] px-3 py-1.5 text-sm font-medium text-[#0B1C30] hover:bg-[#F1F4FF] active:scale-[0.98] transition-all"
          >
            Back to latest
          </button>
        </div>
      </div>
      {error && <p className="mt-2 text-sm text-[#BA1A1A]">{error}</p>}
    </div>
  );
}
