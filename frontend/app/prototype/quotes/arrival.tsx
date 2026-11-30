"use client";

// PROTOTYPE, throwaway. How a verified V1 answer arrives over time; mock timers only (the page owns the clock `t`).
// V5 today's token streaming, V6 sentence by sentence, V7 all Quotes first and the sentences slotting in above them.

import { Icon } from "@/components/ui/icon";
import { quotesOf, type Exchange } from "./mock-data";
import { AiBadge, InlineQuote, REMOVED_SENTENCE_NOTE, SentenceBlock } from "./variants";

export interface ArrivalProps {
  exchange: Exchange;
  /** Milliseconds since the question was sent. */
  t: number;
  /** Show "Summary sentence removed: …" where a failed sentence's text was removed. */
  note: boolean;
}

/** Retrieval and the reranker: when the Quotes are known. */
export const QUOTES_AT = 1400;
/** Today: the first token after retrieval and the start of generation. */
const STREAM_AT = 1500;
/** One word of a local model streaming at roughly 12–15 tokens a second. */
const WORD_MS = 80;
/** Checking all sentences once the whole text has arrived (V5). */
const CHECK_MS = 1200;
/** How long V5 shows the failed sentence struck through before removing it. */
const STRUCK_MS = 1500;
/** Writing and checking each sentence (V6, V7): its tokens plus the number rule and the NLI model. */
const SENTENCE_MS = [1900, 2300, 2000, 2100];

/** When sentence i is written and checked, in V6 and V7. */
function sentenceDone(i: number): number {
  return QUOTES_AT + SENTENCE_MS.slice(0, i + 1).reduce((a, b) => a + b, 0);
}

function streamWords(exchange: Exchange): string[] {
  return exchange.baseline.replace(/\*\*/g, "").split(" ");
}

/** When the whole of an arrival variant has settled, so the page can stop its clock. */
export function arrivalEnd(variant: string, exchange: Exchange): number {
  if (variant === "V5") return STREAM_AT + streamWords(exchange).length * WORD_MS + CHECK_MS + STRUCK_MS;
  return sentenceDone((exchange.summary?.length ?? 1) - 1);
}

function Working({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-2 py-1 text-xs text-fg-muted">
      <span className="inline-block size-3 rounded-full border-2 border-accent/30 border-t-accent animate-spin" />
      {children}
    </div>
  );
}

/** A grey bar where a sentence is being written and checked. */
function SentenceSkeleton() {
  return (
    <div className="space-y-1.5 py-1">
      <div className="flex items-center gap-2 text-[11px] text-fg-subtle">
        <Icon name="fact_check" className="text-[14px]" />
        Checking against the documentation…
      </div>
      <div className="h-3 w-11/12 rounded-sm bg-surface-muted animate-pulse" />
      <div className="h-3 w-2/3 rounded-sm bg-surface-muted animate-pulse" />
    </div>
  );
}

const SUMMARY_BADGE = "Summary written by AI · each sentence checked against the Quote under it";

// ---------- V5 today's token streaming ----------

export function V5Stream({ exchange, t, note }: ArrivalProps) {
  const words = streamWords(exchange);
  const streamed = Math.max(0, Math.floor((t - STREAM_AT) / WORD_MS));
  const streamEnd = STREAM_AT + words.length * WORD_MS;
  const checked = streamEnd + CHECK_MS;
  const quotes = quotesOf(exchange);
  const summary = exchange.summary ?? [];

  if (t < STREAM_AT) return <Working>Searching the documentation…</Working>;
  if (t < checked) {
    return (
      <div>
        <div className="whitespace-pre-wrap break-words">
          {words.slice(0, streamed).join(" ")}
          {t < streamEnd && (
            <span className="inline-block w-[2px] h-[1em] bg-accent ml-0.5 align-middle animate-pulse" />
          )}
        </div>
        {t >= streamEnd && <Working>Checking the answer against the documentation…</Working>}
      </div>
    );
  }
  const failed = t < checked + STRUCK_MS ? "mark" : "remove";
  return (
    <div className="space-y-2">
      <AiBadge>{SUMMARY_BADGE}</AiBadge>
      {summary.map((s, i) => (
        <SentenceBlock key={i} sentence={s} quotes={quotes} open failed={failed} note={note} />
      ))}
    </div>
  );
}

// ---------- V6 sentence by sentence ----------

export function V6Sentences({ exchange, t, note }: ArrivalProps) {
  const quotes = quotesOf(exchange);
  const summary = exchange.summary ?? [];
  if (t < QUOTES_AT) return <Working>Searching the documentation…</Working>;
  const done = summary.filter((_, i) => t >= sentenceDone(i)).length;
  return (
    <div className="space-y-2">
      <AiBadge>{SUMMARY_BADGE}</AiBadge>
      {summary.slice(0, done).map((s, i) => (
        <SentenceBlock key={i} sentence={s} quotes={quotes} open failed="remove" note={note} />
      ))}
      {done < summary.length && <SentenceSkeleton />}
    </div>
  );
}

// ---------- V7 all Quotes first, sentences slot in above them ----------

export function V7QuotesFirst({ exchange, t, note }: ArrivalProps) {
  const quotes = quotesOf(exchange);
  const summary = exchange.summary ?? [];
  if (t < QUOTES_AT) return <Working>Searching the documentation…</Working>;
  const done = summary.filter((_, i) => t >= sentenceDone(i)).length;
  const finished = done === summary.length;
  const used = new Set(summary.flatMap((s) => s.quotes));
  /** The sentence written above a Quote: the first sentence that names it, once that sentence is done. */
  const sentenceAbove = new Map<number, number>();
  summary.forEach((s, i) => {
    if (i < done && !sentenceAbove.has(s.quotes[0])) sentenceAbove.set(s.quotes[0], i);
  });

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-3">
        <AiBadge>{SUMMARY_BADGE}</AiBadge>
        {!finished && (
          <span className="flex items-center gap-1.5 text-[11px] text-fg-subtle">
            <span className="inline-block size-2.5 rounded-full border-2 border-accent/30 border-t-accent animate-spin" />
            Writing the summary, one checked sentence at a time…
          </span>
        )}
      </div>
      {quotes.map((q) => {
        const i = sentenceAbove.get(q.number);
        const s = i == null ? null : summary[i];
        const unused = finished && !used.has(q.number);
        return (
          <div key={q.number} className={unused ? "opacity-40" : ""}>
            {s &&
              (s.supported ? (
                <span className="text-fg">{s.text}</span>
              ) : (
                note && (
                  <p className="text-[11px] italic text-fg-subtle">{REMOVED_SENTENCE_NOTE}</p>
                )
              ))}
            {unused && <p className="text-[11px] text-fg-subtle">Found, but no sentence of the answer uses it:</p>}
            <InlineQuote quote={q} open />
          </div>
        );
      })}
    </div>
  );
}

export const ARRIVALS = [
  { key: "V5", name: "Arrival: token stream (today)", Component: V5Stream },
  { key: "V6", name: "Arrival: sentence by sentence", Component: V6Sentences },
  { key: "V7", name: "Arrival: Quotes first", Component: V7QuotesFirst },
] as const;
