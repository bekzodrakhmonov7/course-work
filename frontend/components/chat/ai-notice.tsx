"use client";

import type { AiNotice } from "@/lib/api";
import { Button } from "@/components/ui/button";

export interface AiNoticePanelProps {
  notice: AiNotice;
  /** "I understand"; left out when the notice is reopened read only. */
  onAcknowledge?: () => void;
  /** "Close" of the notice reopened read only. */
  onClose?: () => void;
  acknowledging?: boolean;
  error?: string;
}

/**
 * The AI notice over the question box, until the user presses "I understand": informing, not asking consent. Reopened
 * read only from "Details", it has "Close" in its place.
 */
export function AiNoticePanel({
  notice,
  onAcknowledge,
  onClose,
  acknowledging = false,
  error = "",
}: AiNoticePanelProps) {
  return (
    <section
      aria-labelledby="ai-notice-title"
      className="max-w-3xl mx-auto mb-3 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-5 py-4 text-sm text-[#0F172A]"
    >
      <h2 id="ai-notice-title" className="font-semibold mb-2">
        {notice.title}
      </h2>
      <ul className="list-disc pl-5 space-y-1 text-[#334155]">
        {notice.points.map((point) => (
          <li key={point}>{point}</li>
        ))}
      </ul>
      {error && (
        <p role="alert" className="mt-2 text-[#DC2626]">
          {error}
        </p>
      )}
      <div className="mt-3 flex justify-end">
        {onAcknowledge ? (
          <Button size="sm" onClick={onAcknowledge} disabled={acknowledging}>
            I understand
          </Button>
        ) : (
          <Button size="sm" variant="secondary" type="button" onClick={onClose}>
            Close
          </Button>
        )}
      </div>
    </section>
  );
}
