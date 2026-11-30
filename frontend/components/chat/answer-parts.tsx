"use client";

import { useState } from "react";
import Link from "next/link";
import type { AnswerPart, Quote } from "@/lib/api";
import { Icon } from "@/components/ui/icon";
import { pageHref } from "./source-links";

/** What fills the wait while the next sentence of an answer is written and checked. */
export const CHECKING_PLACEHOLDER = "Checking against the documentation…";

/** Over an answer built from quotes: who wrote the sentences, and where they come from. */
export const ANSWER_BADGE = "Summary written by AI · each sentence quotes the documentation under it";

/** Over the quotes of a sentence removed as not confirmed by them, in place of its text. */
export const REMOVED_SENTENCE_NOTE = "Summary sentence removed: not confirmed by the documentation.";

/** Once, over the quotes of an answer whose sentences the checking model could not check: none of them is shown. */
export const UNCHECKED_ANSWER_NOTE = "This answer could not be checked against the documentation: only its quotes are shown.";

/** A table cell as the documentation's passages write it: `row, Header = value.` */
const CELL = /([^,=]+?), ([^=,]+?) = (.*?)\.(?=\s|$)/g;

/** A quote that is one table row, as its headers and values; null for any other sentence. */
function rowOf(text: string): [string, string][] | null {
  const cells = [...text.matchAll(CELL)];
  if (cells.length === 0 || cells.map((c) => c[0]).join("").trim() !== text.trim()) return null;
  const row = cells[0][1].trim();
  if (cells.some((c) => c[1].trim() !== row)) return null;
  return cells.map((c) => [c[2].trim(), c[3].trim()]);
}

/** A quote's text word for word; a table row as a small table with its headers. */
function QuoteText({ text }: { text: string }) {
  const row = rowOf(text);
  if (!row) return <>{text}</>;
  return (
    <table className="text-xs border border-line bg-white my-1">
      <thead>
        <tr>
          {row.map(([header], i) => (
            <th key={i} className="border border-line px-2 py-1 text-left font-medium text-fg-muted bg-surface-subtle">
              {header}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        <tr>
          {row.map(([, value], i) => (
            <td key={i} className="border border-line px-2 py-1 text-fg">
              {value}
            </td>
          ))}
        </tr>
      </tbody>
    </table>
  );
}

/** Where a quote comes from: its page or attachment and version, a link unless deleted, marked once changed. */
function QuoteSource({ quote }: { quote: Quote }) {
  const label = (
    <>
      <Icon name={quote.source_type === "attachment" ? "attach_file" : "description"} className="text-[14px]" />
      {quote.title}
      {quote.version != null && <span className="text-fg-subtle font-normal">· v{quote.version}</span>}
      {quote.outdated && (
        <span
          role="img"
          aria-label="Changed since this answer"
          title="Changed since this answer"
          className="size-1.5 rounded-full bg-warning"
        />
      )}
    </>
  );
  const className = "inline-flex items-center gap-1 text-xs font-medium";
  if (quote.gone) return <span className={`${className} text-fg-subtle`}>{label}</span>;
  return (
    <Link href={pageHref(quote)} className={`${className} text-accent hover:underline`}>
      {label}
    </Link>
  );
}

/**
 * The quotes of one sentence under it, open; the one "Hide" of the sentence, on its last quote, folds them all to a
 * chip that opens them again.
 */
function SentenceQuotes({ quotes }: { quotes: Quote[] }) {
  const [open, setOpen] = useState(true);
  if (quotes.length === 0) return null;
  if (!open) {
    const titles = [...new Set(quotes.map((q) => q.title))].join(", ");
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="ml-1 inline-flex items-center gap-1 rounded-sm bg-success-subtle px-1.5 py-0.5 align-middle text-[11px] font-medium text-success hover:brightness-95"
      >
        <Icon name="format_quote" className="text-[12px]" />
        {quotes.length === 1 ? "Quote" : "Quotes"} {quotes.map((q) => q.number).join(", ")} · {titles}
        <Icon name="expand_more" className="text-[12px]" />
      </button>
    );
  }
  return (
    <>
      {quotes.map((quote, i) => (
        <figure
          key={quote.number}
          className="mt-1.5 mb-1 border-l-[3px] border-success/60 bg-success-subtle/60 pl-3 pr-2 py-1.5"
        >
          <blockquote className="text-fg">
            <QuoteText text={quote.content} />
          </blockquote>
          <figcaption className="mt-1 flex items-center gap-2">
            <span className="text-[11px] font-semibold text-success">{quote.number}</span>
            <QuoteSource quote={quote} />
            {i === quotes.length - 1 && (
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="ml-auto inline-flex items-center gap-0.5 rounded-sm border border-success/40 bg-white px-1.5 py-0.5 text-[11px] font-medium text-success hover:bg-success-subtle"
              >
                <Icon name="expand_less" className="text-[14px]" />
                Hide
              </button>
            )}
          </figcaption>
        </figure>
      ))}
    </>
  );
}

/** A quote shown under an earlier sentence, pointed to by its number. */
function EarlierQuote({ number }: { number: number }) {
  return (
    <span
      title={`Quote ${number}, above`}
      className="ml-1 inline-flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded-sm bg-success-subtle text-[11px] font-semibold text-success align-middle"
    >
      {number}
    </span>
  );
}

/** Where the next sentence is being written and checked. */
function CheckingPlaceholder() {
  return (
    <div role="status" className="space-y-1.5 py-1">
      <div className="flex items-center gap-2 text-[11px] text-fg-subtle">
        <Icon name="fact_check" className="text-[14px]" />
        {CHECKING_PLACEHOLDER}
      </div>
      <div className="h-3 w-11/12 rounded-sm bg-surface-muted animate-pulse" />
      <div className="h-3 w-2/3 rounded-sm bg-surface-muted animate-pulse" />
    </div>
  );
}

/**
 * An answer built from quotes: each sentence followed by its quotes, open, the documentation word for word; a quote
 * shown under an earlier sentence is pointed to by its number. A removed sentence's text is never shown: its quotes
 * stand alone under a very small note. A sentence the checking model could not check is never shown either: its quotes
 * stand alone, the first of them under a note that the answer could not be checked. While it is `streaming`, the next
 * sentence's place is held by a "checking" placeholder.
 */
export function AnswerParts({ parts, streaming }: { parts: AnswerPart[]; streaming: boolean }) {
  return (
    <div className="space-y-2">
      {parts.length > 0 && (
        <span className="inline-flex items-center gap-1 rounded-sm bg-surface-muted px-1.5 py-0.5 text-[11px] font-medium text-fg-muted">
          <Icon name="auto_awesome" className="text-[12px]" />
          {ANSWER_BADGE}
        </span>
      )}
      {parts.map((part, i) => {
        if (part.kind === "unchecked") {
          const first = parts.findIndex((p) => p.kind === "unchecked") === i;
          return (
            <div key={i}>
              {first && <p className="text-[11px] italic text-fg-subtle">{UNCHECKED_ANSWER_NOTE}</p>}
              <SentenceQuotes quotes={part.quotes} />
            </div>
          );
        }
        if (part.kind === "removed") {
          // Its quotes all shown before, nothing of it is left to show, not even its note.
          if (part.quotes.length === 0) return null;
          return (
            <div key={i}>
              <p className="text-[11px] italic text-fg-subtle">{REMOVED_SENTENCE_NOTE}</p>
              <SentenceQuotes quotes={part.quotes} />
            </div>
          );
        }
        const own = new Set(part.quotes.map((q) => q.number));
        return (
          <div key={i}>
            <span className="text-fg">{part.text}</span>
            {part.quote_numbers
              .filter((n) => !own.has(n))
              .map((n) => (
                <EarlierQuote key={n} number={n} />
              ))}
            <SentenceQuotes quotes={part.quotes} />
          </div>
        );
      })}
      {streaming && <CheckingPlaceholder />}
    </div>
  );
}
