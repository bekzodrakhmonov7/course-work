"use client";

import { useState } from "react";
import Link from "next/link";
import type { AnswerPart, Quote } from "@/lib/api";
import { Icon } from "@/components/ui/icon";
import { pageHref } from "./source-links";

/** What fills the wait while the next sentence of an answer is written and checked. */
export const CHECKING_PLACEHOLDER = "Checking against the documentation…";

/** Over an answer built from quotes: who wrote the sentences, then where they come from. */
export const ANSWER_BADGE = ["Summary written by AI", "each sentence quotes the documentation under it"] as const;

/** In place of a sentence removed as not confirmed by its quotes, over those quotes. */
export const removedNote = (quotes: number) =>
  `A summary sentence was removed here: the documentation did not confirm it. Its ${quotes === 1 ? "quote stays" : "quotes stay"}.`;

/**
 * Once, over the quotes of the sentences the checking model could not check, none of which is shown: the `whole`
 * answer when it has no other sentence, else the part of it from there on.
 */
export const uncheckedNote = (whole: boolean, quotes: number) =>
  `This ${whole ? "answer" : "part"} could not be checked against the documentation, so only its ${quotes === 1 ? "quote is" : "quotes are"} shown.`;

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
    <table className="my-0.5 border border-line bg-surface text-xs">
      <thead>
        <tr>
          {row.map(([header], i) => (
            <th key={i} className="border border-line bg-surface-subtle px-2 py-1 text-left font-medium text-fg-muted">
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

const NUMBER_CLASS =
  "inline-flex h-4.5 min-w-4.5 shrink-0 items-center justify-center rounded-sm border border-success/25 bg-success-subtle px-1 text-[11px] font-semibold leading-4 text-success";

/**
 * A quote's number, the one mark the green of "from the documentation" is kept for: on the quote itself, and after a
 * sentence that rests on a quote not shown under it, where `title` says which quote that is.
 */
function QuoteNumber({ number, title, className = "" }: { number: number; title?: string; className?: string }) {
  return (
    <span title={title} className={`${NUMBER_CLASS} ${className}`}>
      <span className="sr-only">Quote </span>
      {number}
    </span>
  );
}

/** Where a quote comes from: its page or attachment, a link unless deleted, its version, and a tag once that changed. */
function QuoteSource({ quote }: { quote: Quote }) {
  const label = (
    <>
      <Icon name={quote.source_type === "attachment" ? "attach_file" : "description"} className="text-[14px]" />
      {quote.title}
    </>
  );
  const className = "inline-flex min-w-0 items-center gap-1 font-medium";
  return (
    <figcaption className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-muted">
      {quote.gone ? (
        <span className={`${className} text-fg-subtle`}>{label}</span>
      ) : (
        <Link href={pageHref(quote)} className={`${className} text-accent hover:underline`}>
          {label}
        </Link>
      )}
      {quote.version != null && <span>version {quote.version}</span>}
      {quote.outdated && (
        <span className="rounded-sm bg-warning-subtle px-1.5 font-medium text-warning">Changed since this answer</span>
      )}
    </figcaption>
  );
}

/** The quotes of one sentence under it, the documentation word for word, each a plain box with its number. */
function Quotes({ quotes }: { quotes: Quote[] }) {
  return (
    <>
      {quotes.map((quote) => (
        <figure key={quote.number} className="mt-2 flex gap-2.5 rounded-lg border border-line bg-surface-subtle px-3 py-2.5">
          <QuoteNumber number={quote.number} className="mt-px" />
          <div className="min-w-0">
            <blockquote className="text-sm text-fg">
              <QuoteText text={quote.content} />
            </blockquote>
            <QuoteSource quote={quote} />
          </div>
        </figure>
      ))}
    </>
  );
}

/** After a sentence, whose line is taller than a number: lifted to sit in the middle of it. */
const AFTER_SENTENCE = "ml-1.5 align-[2px]";

/** While the quotes are hidden, the numbers of those a sentence or note stands on, in their place after it. */
function HiddenQuotes({ quotes, className = "ml-1.5" }: { quotes: Quote[]; className?: string }) {
  return (
    <>
      {quotes.map((quote) => (
        <QuoteNumber
          key={quote.number}
          number={quote.number}
          title={`Quote ${quote.number}: ${quote.title}`}
          className={className}
        />
      ))}
    </>
  );
}

/** Where the next sentence is being written and checked. */
function CheckingPlaceholder() {
  return (
    <div role="status" className="space-y-1.5 py-1">
      <div className="flex items-center gap-1.5 text-xs text-fg-muted">
        <Icon name="fact_check" className="text-[14px]" />
        {CHECKING_PLACEHOLDER}
      </div>
      <div className="h-3 w-11/12 animate-pulse rounded-sm bg-surface-muted" />
      <div className="h-3 w-2/3 animate-pulse rounded-sm bg-surface-muted" />
    </div>
  );
}

/**
 * An answer built from quotes: each sentence followed by its quotes, the documentation word for word; a quote shown
 * under an earlier sentence is pointed to by its number. One button over the answer hides all its quotes and shows
 * them again; while they are hidden each sentence keeps the numbers of its quotes after it. A removed sentence's text
 * is never shown: its quotes stand alone under a small note. A sentence the checking model could not check is never
 * shown either: its quotes stand alone, the first of them under a note saying so. While it is `streaming`, the next
 * sentence's place is held by a "checking" placeholder.
 */
export function AnswerParts({ parts, streaming }: { parts: AnswerPart[]; streaming: boolean }) {
  const [shown, setShown] = useState(true);
  const unchecked = parts.filter((part) => part.kind === "unchecked");
  const uncheckedQuotes = unchecked.flatMap((part) => part.quotes);
  return (
    <div>
      {parts.length > 0 && (
        <div className="flex min-h-7 flex-wrap items-center gap-x-3 gap-y-1">
          <p className="flex-[1_1_320px] text-xs text-fg-muted">
            <span className="font-medium text-fg">{ANSWER_BADGE[0]}</span> · {ANSWER_BADGE[1]}
          </p>
          {parts.some((part) => part.quotes.length > 0) && (
            <button
              type="button"
              onClick={() => setShown(!shown)}
              className="h-6 rounded-md border border-line bg-surface px-2 text-xs font-medium text-fg-muted transition-colors hover:bg-surface-muted hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent"
            >
              {shown ? "Hide quotes" : "Show quotes"}
            </button>
          )}
        </div>
      )}
      <div className={`flex flex-col gap-4 ${parts.length > 0 ? "mt-2" : ""}`}>
        {parts.map((part, i) => {
          if (part.kind === "unchecked") {
            const first = unchecked[0] === part;
            // Its quotes hidden, a later one leaves nothing: the note of the first carries the numbers of them all.
            if (!first && !shown) return null;
            return (
              <div key={i}>
                {first && (
                  <p className="flex items-start gap-1.5 rounded-md bg-warning-subtle px-2.5 py-1.5 text-xs text-warning">
                    <Icon name="warning" className="mt-px text-[14px]" />
                    <span>
                      {uncheckedNote(unchecked.length === parts.length, uncheckedQuotes.length)}
                      {!shown && <HiddenQuotes quotes={uncheckedQuotes} />}
                    </span>
                  </p>
                )}
                {shown && <Quotes quotes={part.quotes} />}
              </div>
            );
          }
          if (part.kind === "removed") {
            // Its quotes all shown before, nothing of it is left to show, not even its note.
            if (part.quotes.length === 0) return null;
            return (
              <div key={i}>
                <p className="flex items-start gap-1.5 text-xs text-fg-muted">
                  <Icon name="remove_circle" className="mt-px text-[14px]" />
                  <span>
                    {removedNote(part.quotes.length)}
                    {!shown && <HiddenQuotes quotes={part.quotes} />}
                  </span>
                </p>
                {shown && <Quotes quotes={part.quotes} />}
              </div>
            );
          }
          const own = new Set(part.quotes.map((q) => q.number));
          return (
            <div key={i}>
              <p className="text-fg">
                {part.text}
                {part.quote_numbers
                  .filter((n) => !own.has(n))
                  .map((n) => (
                    <QuoteNumber key={n} number={n} title={`Also rests on quote ${n}, above`} className={AFTER_SENTENCE} />
                  ))}
                {!shown && <HiddenQuotes quotes={part.quotes} className={AFTER_SENTENCE} />}
              </p>
              {shown && <Quotes quotes={part.quotes} />}
            </div>
          );
        })}
        {streaming && <CheckingPlaceholder />}
      </div>
    </div>
  );
}
