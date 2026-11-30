"use client";

// PROTOTYPE, throwaway. Five ways to present an answer with verbatim Quotes; see page.tsx.

import { Fragment, useState, type ReactNode } from "react";
import type { ChatSource } from "@/lib/api";
import { Icon } from "@/components/ui/icon";
import { MarkdownRenderer } from "@/components/markdown-renderer";
import { SourceLinks, sourceNumberLinks } from "@/components/chat/source-links";
import { pageHref, quotesOf, type Exchange, type Quote, type Sentence, type SummarySentence } from "./mock-data";

export interface VariantProps {
  exchange: Exchange;
  /** V1: Quotes open under each sentence, or folded behind a chip. */
  quotesOpen: boolean;
  /** What happens to a summary sentence the NLI check did not support. */
  failed: "mark" | "remove";
}

// ---------- small shared pieces (deliberately only the leaf bits) ----------

const NOT_FOUND_ICON = "search_off";

export function NotFound({ exchange }: { exchange: Exchange }) {
  return (
    <div className="flex items-start gap-2 text-fg">
      <Icon name={NOT_FOUND_ICON} className="text-[18px] text-fg-muted mt-0.5" />
      <p>{exchange.baseline}</p>
    </div>
  );
}

export function AiBadge({ children = "Written by AI · may be wrong" }: { children?: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-sm bg-surface-muted px-1.5 py-0.5 text-[11px] font-medium text-fg-muted">
      <Icon name="auto_awesome" className="text-[12px]" />
      {children}
    </span>
  );
}

function DocBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded-sm bg-success-subtle px-1.5 py-0.5 text-[11px] font-medium text-success">
      <Icon name="format_quote" className="text-[12px]" />
      Word for word from the documentation
    </span>
  );
}

function PageLink({ title, version }: { title: string; version?: number }) {
  return (
    <a href={pageHref(title)} className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
      <Icon name="description" className="text-[14px]" />
      {title}
      {version != null && <span className="text-fg-subtle font-normal">· v{version}</span>}
      <Icon name="open_in_new" className="text-[12px]" />
    </a>
  );
}

function QuoteNumber({ n, active = false }: { n: number; active?: boolean }) {
  return (
    <span
      className={`inline-flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded-sm text-[11px] font-semibold ${
        active ? "bg-accent text-white" : "bg-accent-subtle text-accent"
      }`}
    >
      {n}
    </span>
  );
}

/** A sentence verbatim; a table row as a mini table with its headers. */
function SentenceText({ sentence, emphasise = false }: { sentence: Sentence; emphasise?: boolean }) {
  if (sentence.row) {
    return (
      <table className="text-xs border border-line bg-white my-1">
        <thead>
          <tr>
            {sentence.row.map(([h]) => (
              <th key={h} className="border border-line px-2 py-1 text-left font-medium text-fg-muted bg-surface-subtle">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            {sentence.row.map(([h, v]) => (
              <td key={h} className="border border-line px-2 py-1 text-fg">
                {emphasise ? <Values text={v} /> : v}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    );
  }
  return <>{emphasise ? <Values text={sentence.text} /> : sentence.text}</>;
}

/** Numbers, amounts and durations in bold, so the value is what the eye lands on. */
const VALUE = /(EUR\s?\d+|\d+\s(?:minutes?|hours?|working days|months|calendar year)|\d+ December|\btwelve months\b|\b\d+\b)/g;
function Values({ text }: { text: string }) {
  const parts = text.split(VALUE);
  return (
    <>
      {parts.map((p, i) =>
        i % 2 === 1 ? (
          <strong key={i} className="font-semibold text-fg">
            {p}
          </strong>
        ) : (
          <Fragment key={i}>{p}</Fragment>
        ),
      )}
    </>
  );
}

function FallbackNote() {
  return (
    <p className="flex items-start gap-1.5 text-xs text-fg-muted">
      <Icon name="info" className="text-[14px] mt-px" />
      No written summary this time: it could not be checked against the documentation. Here are the sentences the
      answer is based on.
    </p>
  );
}

function RemovedNote({ count }: { count: number }) {
  return (
    <p className="flex items-start gap-1.5 text-xs text-warning">
      <Icon name="content_cut" className="text-[14px] mt-px" />
      {count === 1 ? "1 sentence" : `${count} sentences`} of the summary removed: the documentation does not say it.
    </p>
  );
}

/** A summary sentence that failed the check, shown marked. */
function FailedSentence({ s, children }: { s: SummarySentence; children?: ReactNode }) {
  return (
    <span className="rounded-sm bg-danger-subtle px-1 text-danger">
      <span className="line-through decoration-danger/60">{s.text}</span>{" "}
      <span className="inline-flex items-center gap-0.5 text-[11px] font-semibold no-underline">
        <Icon name="error" className="text-[12px]" />
        Not supported by the documentation{s.failure ? ` — ${s.failure}` : ""}
      </span>
      {children}
    </span>
  );
}

function visibleSummary(summary: SummarySentence[], failed: VariantProps["failed"]) {
  const removed = summary.filter((s) => !s.supported).length;
  const shown = failed === "remove" ? summary.filter((s) => s.supported) : summary;
  return { shown, removed };
}

// ---------- V0 Baseline: today's look ----------

function toChatSources(exchange: Exchange): ChatSource[] {
  return exchange.passages.map((p) => ({
    chunk_id: `c${p.number}`,
    page_id: `p-${p.pageTitle}`,
    hub_id: "h",
    chunk_index: p.number,
    source_type: "page",
    attachment_id: null,
    content: p.sentences.map((s) => s.text).join(" "),
    title: p.pageTitle,
    number: p.number,
    version: p.version,
  }));
}

export function V0Baseline({ exchange }: VariantProps) {
  if (exchange.end === "not_found") return <NotFound exchange={exchange} />;
  const sources = toChatSources(exchange);
  const { remarkPlugin, components } = sourceNumberLinks(sources);
  return (
    <>
      <div className="chat-markdown">
        <MarkdownRenderer content={exchange.baseline} remarkPlugins={[remarkPlugin]} components={components} />
      </div>
      <SourceLinks sources={sources} />
    </>
  );
}

// ---------- V1 Inline quotes: each sentence followed by its Quote ----------

/** A Quote under its sentence: open, with "Hide" to fold it into a chip, or folded, opening on a click. */
export function InlineQuote({ quote, open }: { quote: Quote; open: boolean }) {
  const [expanded, setExpanded] = useState(open);
  if (!expanded) {
    return (
      <button
        type="button"
        onClick={() => setExpanded(true)}
        className="ml-1 inline-flex items-center gap-1 rounded-sm bg-success-subtle px-1.5 py-0.5 align-middle text-[11px] font-medium text-success hover:brightness-95"
      >
        <Icon name="format_quote" className="text-[12px]" />
        Quote · {quote.passage.pageTitle}
        <Icon name="expand_more" className="text-[12px]" />
      </button>
    );
  }
  return (
    <figure className="mt-1.5 mb-1 border-l-[3px] border-success/60 bg-success-subtle/60 pl-3 pr-2 py-1.5">
      <blockquote className="text-fg">
        <SentenceText sentence={quote.sentence} />
      </blockquote>
      <figcaption className="mt-1 flex items-center gap-2">
        <PageLink title={quote.passage.pageTitle} version={quote.passage.version} />
        <button
          type="button"
          onClick={() => setExpanded(false)}
          className="ml-auto inline-flex items-center gap-0.5 rounded-sm border border-success/40 bg-white px-1.5 py-0.5 text-[11px] font-medium text-success hover:bg-success-subtle"
        >
          <Icon name="expand_less" className="text-[14px]" />
          Hide
        </button>
      </figcaption>
    </figure>
  );
}

export const REMOVED_SENTENCE_NOTE = "Summary sentence removed: not confirmed by the documentation.";

/**
 * One summary sentence with its Quotes under it. A sentence that failed the check is either marked, or its text is
 * removed and its Quotes stay on their own, with or without a subtle note.
 */
export function SentenceBlock({
  sentence,
  quotes,
  open,
  failed,
  note = true,
}: {
  sentence: SummarySentence;
  quotes: Quote[];
  open: boolean;
  failed: VariantProps["failed"];
  note?: boolean;
}) {
  const own = sentence.quotes.map((n) => quotes[n - 1]);
  const removed = !sentence.supported && failed === "remove";
  return (
    <div>
      {removed ? (
        note && <p className="text-[11px] italic text-fg-subtle">{REMOVED_SENTENCE_NOTE}</p>
      ) : sentence.supported ? (
        <span className="text-fg">{sentence.text}</span>
      ) : (
        <FailedSentence s={sentence} />
      )}
      {own.map((q) => (
        <InlineQuote key={q.number} quote={q} open={open} />
      ))}
    </div>
  );
}

export function V1Inline({ exchange, quotesOpen, failed }: VariantProps) {
  if (exchange.end === "not_found") return <NotFound exchange={exchange} />;
  const quotes = quotesOf(exchange);
  if (!exchange.summary) {
    return (
      <div className="space-y-2">
        <FallbackNote />
        {quotes.map((q) => (
          <InlineQuote key={q.number} quote={q} open />
        ))}
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <AiBadge>Summary written by AI · each sentence checked against the Quote under it</AiBadge>
      {exchange.summary.map((s, i) => (
        <SentenceBlock key={i} sentence={s} quotes={quotes} open={quotesOpen} failed={failed} />
      ))}
    </div>
  );
}

// ---------- V2 Quotes first: documentation on top, summary below ----------

/** One passage with its Quotes highlighted in place, one neighbouring sentence of context either side, gaps as "…". */
function PassageWithQuotes({ quotes }: { quotes: Quote[] }) {
  const { passage } = quotes[0];
  const numberOf = new Map(quotes.map((q) => [q.sentence.id, q.number]));
  const picked = passage.sentences.map((s) => numberOf.has(s.id));
  const near = passage.sentences.map((s, i) => picked[i] || (!s.row && (picked[i - 1] || picked[i + 1])));
  return (
    <li>
      <div className="text-fg-subtle text-[13px] leading-relaxed">
        {passage.sentences.map((s, i) => {
          if (!near[i]) return i === 0 || near[i - 1] ? <Fragment key={s.id}>… </Fragment> : null;
          const n = numberOf.get(s.id);
          if (n == null) return <Fragment key={s.id}>{s.text} </Fragment>;
          return s.row ? (
            <div key={s.id} className="my-1 flex items-start gap-1.5 rounded-sm bg-yellow-100 p-1">
              <QuoteNumber n={n} />
              <SentenceText sentence={s} />
            </div>
          ) : (
            <Fragment key={s.id}>
              <QuoteNumber n={n} /> <mark className="bg-yellow-100 text-fg rounded-sm px-0.5">{s.text}</mark>{" "}
            </Fragment>
          );
        })}
      </div>
      <PageLink title={passage.pageTitle} version={passage.version} />
    </li>
  );
}

export function V2QuotesFirst({ exchange, failed }: VariantProps) {
  if (exchange.end === "not_found") return <NotFound exchange={exchange} />;
  const quotes = quotesOf(exchange);
  return (
    <div className="space-y-4">
      <section>
        <h3 className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-fg-muted">
          From the documentation <DocBadge />
        </h3>
        <ol className="space-y-3">
          {[...new Set(quotes.map((q) => q.passage))].map((p) => (
            <PassageWithQuotes key={p.number} quotes={quotes.filter((q) => q.passage === p)} />
          ))}
        </ol>
      </section>
      <section className="border-t border-dashed border-line pt-3">
        <h3 className="mb-1.5 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-fg-muted">
          Summary <AiBadge />
        </h3>
        {!exchange.summary ? (
          <FallbackNote />
        ) : (
          (() => {
            const { shown, removed } = visibleSummary(exchange.summary, failed);
            return (
              <>
                <p className="text-fg-muted">
                  {shown.map((s, i) => (
                    <Fragment key={i}>
                      {s.supported ? s.text : <FailedSentence s={s} />}{" "}
                      {s.quotes.map((n) => (
                        <QuoteNumber key={n} n={n} />
                      ))}{" "}
                    </Fragment>
                  ))}
                </p>
                {failed === "remove" && removed > 0 && (
                  <div className="mt-1.5">
                    <RemovedNote count={removed} />
                  </div>
                )}
              </>
            );
          })()
        )}
      </section>
    </div>
  );
}

// ---------- V3 Side by side: summary left, Quotes right, linked on hover ----------

export function V3SideBySide({ exchange, failed }: VariantProps) {
  const [hoverQuotes, setHoverQuotes] = useState<number[]>([]);
  const [hoverQuote, setHoverQuote] = useState<number | null>(null);
  if (exchange.end === "not_found") return <NotFound exchange={exchange} />;
  const quotes = quotesOf(exchange);
  const summary = exchange.summary ? visibleSummary(exchange.summary, failed) : null;
  return (
    <div className="grid grid-cols-[1fr_1.15fr] gap-4">
      <section>
        <h3 className="mb-1.5">
          <AiBadge>Summary · written by AI</AiBadge>
        </h3>
        {!summary ? (
          <FallbackNote />
        ) : (
          <ul className="space-y-1">
            {summary.shown.map((s, i) => {
              const lit = hoverQuote != null && s.quotes.includes(hoverQuote);
              return (
                <li
                  key={i}
                  onMouseEnter={() => setHoverQuotes(s.quotes)}
                  onMouseLeave={() => setHoverQuotes([])}
                  className={`cursor-default rounded-sm px-1.5 py-1 transition-colors ${
                    lit ? "bg-yellow-50 ring-2 ring-accent/40" : "hover:bg-accent-subtle"
                  }`}
                >
                  {s.supported ? s.text : <FailedSentence s={s} />}{" "}
                  {s.quotes.map((n) => (
                    <QuoteNumber key={n} n={n} active={lit} />
                  ))}
                </li>
              );
            })}
            {failed === "remove" && summary.removed > 0 && (
              <li className="pt-1">
                <RemovedNote count={summary.removed} />
              </li>
            )}
          </ul>
        )}
      </section>
      <section className="border-l border-line pl-4">
        <h3 className="mb-1.5">
          <DocBadge />
        </h3>
        <ol className="space-y-2">
          {quotes.map((q) => {
            const lit = hoverQuotes.includes(q.number);
            return (
              <li
                key={q.number}
                onMouseEnter={() => setHoverQuote(q.number)}
                onMouseLeave={() => setHoverQuote(null)}
                className={`rounded-md border px-2.5 py-1.5 transition-colors ${
                  lit ? "border-accent bg-yellow-50 ring-2 ring-accent/40" : "border-line bg-surface-subtle"
                }`}
              >
                <div className="flex gap-2">
                  <QuoteNumber n={q.number} active={lit} />
                  <div className="min-w-0 text-[13px] text-fg">
                    <SentenceText sentence={q.sentence} />
                    <div className="mt-0.5">
                      <PageLink title={q.passage.pageTitle} />
                    </div>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      </section>
    </div>
  );
}

// ---------- V4 Quotes only: no generated text at all ----------

export function V4QuotesOnly({ exchange }: VariantProps) {
  if (exchange.end === "not_found") return <NotFound exchange={exchange} />;
  const quotes = quotesOf(exchange);
  const pages = [...new Set(quotes.map((q) => q.passage.pageTitle))];
  return (
    <div className="space-y-3">
      <p className="text-xs text-fg-muted">
        The documentation says, word for word (sentences chosen by AI, text not changed):
      </p>
      {pages.map((title) => {
        const own = quotes.filter((q) => q.passage.pageTitle === title);
        return (
          <section key={title}>
            <PageLink title={title} version={own[0].passage.version} />
            <ul className="mt-1 space-y-1.5 border-l-[3px] border-line-strong pl-3">
              {own.map((q) => (
                <li key={q.number} className="text-[15px] leading-relaxed text-fg">
                  <SentenceText sentence={q.sentence} emphasise />
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

export const VARIANTS = [
  { key: "V0", name: "Baseline (today)", Component: V0Baseline },
  { key: "V1", name: "Inline quotes", Component: V1Inline },
  { key: "V2", name: "Quotes first", Component: V2QuotesFirst },
  { key: "V3", name: "Side by side", Component: V3SideBySide },
  { key: "V4", name: "Quotes only", Component: V4QuotesOnly },
] as const;
