"use client";

import type { AiNotice } from "@/lib/api";
import { Button } from "@/components/ui/button";

export interface AiNoticePanelProps {
  notice: AiNotice;
  onAcknowledge: () => void;
  acknowledging?: boolean;
  error?: string;
}

/** The AI notice over the question box, until the user presses "I understand": informing, not asking consent. */
export function AiNoticePanel({ notice, onAcknowledge, acknowledging = false, error = "" }: AiNoticePanelProps) {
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
        <Button size="sm" onClick={onAcknowledge} disabled={acknowledging}>
          I understand
        </Button>
      </div>
    </section>
  );
}
