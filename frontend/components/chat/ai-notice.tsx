"use client";

import { useId } from "react";
import type { AiNotice } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Icon } from "@/components/ui/icon";
import { Modal } from "@/components/ui/modal";

/** Under the title of the notice while it is due: when it is acknowledged, as the glossary has it. Its points are the
 * server's own words. */
const LEAD = "You acknowledge this once for the whole wiki, and again whenever its text changes.";

/** The notice's points as the server words them, one under another, each with the same plain marker. */
function NoticePoints({ points }: { points: string[] }) {
  return (
    <ul className="space-y-3 text-sm leading-[22px] text-fg">
      {points.map((point) => (
        <li key={point} className="flex gap-3">
          <span aria-hidden className="mt-[9px] size-1.5 shrink-0 rounded-full bg-fg-subtle" />
          {point}
        </li>
      ))}
    </ul>
  );
}

export interface AiNoticeCardProps {
  notice: AiNotice;
  /** "I understand". */
  onAcknowledge: () => void;
  acknowledging?: boolean;
  /** Why acknowledging failed, or "". */
  error?: string;
}

/**
 * The AI notice while it is due: a card in the conversation, where the next answer would be, until the user presses
 * "I understand". Informing, not asking consent; until then the question box stays disabled.
 */
export function AiNoticeCard({ notice, onAcknowledge, acknowledging = false, error = "" }: AiNoticeCardProps) {
  const titleId = useId();
  return (
    <section aria-labelledby={titleId} className="rounded-lg border border-line bg-white">
      <div className="flex items-start gap-3 px-6 pt-5">
        <div className="flex size-9 shrink-0 items-center justify-center rounded-md bg-accent-subtle text-accent">
          <Icon name="info" className="text-[20px]" />
        </div>
        <div className="min-w-0">
          <h2 id={titleId} className="text-lg font-semibold text-fg">
            {notice.title}
          </h2>
          <p className="text-sm text-fg-muted">{LEAD}</p>
        </div>
      </div>
      <div className="px-6 pb-5 pt-4">
        <NoticePoints points={notice.points} />
        {error && (
          <div role="alert" className="mt-4">
            <ErrorBanner message={error} />
          </div>
        )}
      </div>
      <div className="flex items-center justify-between gap-4 rounded-b-lg border-t border-line bg-surface-subtle px-6 py-3">
        <p className="text-xs text-fg-muted">You can read it again from Details under the question box.</p>
        <Button onClick={onAcknowledge} disabled={acknowledging}>
          I understand
        </Button>
      </div>
    </section>
  );
}

/** The AI notice reopened read only from "Details": its full text in a modal, with no "I understand". */
export function AiNoticeModal({ notice, isOpen, onClose }: { notice: AiNotice; isOpen: boolean; onClose: () => void }) {
  return (
    <Modal isOpen={isOpen} onClose={onClose} title={notice.title} size="md">
      <NoticePoints points={notice.points} />
    </Modal>
  );
}
