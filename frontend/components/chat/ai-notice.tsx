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

/** Over the notice's title, on its card and in its dialog: what this text is. */
function Eyebrow() {
  return (
    <>
      <Icon name="info" className="text-[14px]" />
      AI notice
    </>
  );
}

/** A point's first sentence and what follows it. The first says the point, the rest explains it: both are the
 * server's words, cut here and nowhere changed. */
function firstSentence(point: string): [string, string] {
  const cut = /^(.*?[.!?])(\s[\s\S]*)$/.exec(point);
  return cut ? [cut[1], cut[2]] : [point, ""];
}

/** The notice's points as the server words them, numbered, a hairline between two; `roomy` on the card, which is
 * read once, closer in the dialog. */
function NoticePoints({ points, roomy = false }: { points: string[]; roomy?: boolean }) {
  return (
    <ol className="border-t border-line text-base text-fg">
      {points.map((point, i) => {
        const [first, rest] = firstSentence(point);
        return (
          <li
            key={point}
            className={`flex gap-3.5 border-b border-surface-muted px-6 last:border-b-0 ${roomy ? "py-3.5" : "py-3"}`}
          >
            <span aria-hidden className="w-4 shrink-0 text-xs font-medium leading-[22px] tabular-nums text-fg-muted">
              {i + 1}
            </span>
            <p>
              <span className="font-medium">{first}</span>
              {rest}
            </p>
          </li>
        );
      })}
    </ol>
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
    <section aria-labelledby={titleId} className="mx-auto w-full max-w-[640px] rounded-lg border border-line bg-surface">
      <div className="px-6 pb-4 pt-5">
        <p className="flex items-center gap-1.5 text-xs font-medium text-fg-muted">
          <Eyebrow />
        </p>
        <h2 id={titleId} className="mt-1.5 text-xl font-semibold text-fg">
          {notice.title}
        </h2>
        <p className="mt-1 text-sm text-fg-muted">{LEAD}</p>
      </div>
      <NoticePoints points={notice.points} roomy />
      {error && (
        <div role="alert" className="border-t border-line px-6 py-3">
          <ErrorBanner message={error} />
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-b-lg border-t border-line bg-surface-subtle px-6 py-3">
        <p className="text-xs text-fg-muted">You can read it again from Details under the question box.</p>
        <Button onClick={onAcknowledge} disabled={acknowledging}>
          I understand
        </Button>
      </div>
    </section>
  );
}

/** The AI notice reopened read only from "Details": its full text in a dialog, with no "I understand". */
export function AiNoticeModal({ notice, isOpen, onClose }: { notice: AiNotice; isOpen: boolean; onClose: () => void }) {
  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={notice.title}
      eyebrow={<Eyebrow />}
      size="md"
      footer={
        <>
          <p className="flex items-center gap-1.5 text-xs text-success">
            <Icon name="check" className="text-[14px]" />
            You have acknowledged this notice.
          </p>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
        </>
      }
    >
      <NoticePoints points={notice.points} />
    </Modal>
  );
}
