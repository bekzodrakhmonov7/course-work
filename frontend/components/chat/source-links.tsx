"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import type { Components } from "react-markdown";
import type { Root, RootContent, Text } from "mdast";
import type { ChatSource } from "@/lib/api";
import { Icon } from "@/components/ui/icon";
import { SourcePopover } from "./source-popover";

/**
 * The source's number, as the answer names it; nothing for an answer stored before answers named passages. Grey, not
 * the accent of a link, once its page or attachment is deleted.
 */
function SourceNumber({ number, gone }: { number?: number | null; gone?: boolean }) {
  if (number == null) return null;
  return (
    <span
      className={`inline-flex h-4 min-w-4 items-center justify-center rounded-sm px-1 text-[11px] font-semibold ${gone ? "bg-surface-muted text-fg-subtle" : "bg-accent-subtle text-accent"}`}
    >
      {number}
    </span>
  );
}

/** The attachment a source came from; null for a source from its page's text. */
function attachmentOf(source: ChatSource): string | null {
  return source.source_type === "attachment" ? (source.attachment_id ?? null) : null;
}

/**
 * An answer stored before answers named passages kept every passage it was given: its sources are merged as they
 * were then, one chip per attachment. A numbered source is one passage the answer named and is never merged.
 */
function mergeUnnumbered(sources: ChatSource[]): ChatSource[] {
  const seen = new Set<string>();
  return sources.filter((s) => {
    if (s.number != null) return true;
    const attachment = attachmentOf(s);
    const key = attachment ? `attachment:${attachment}` : `page:${s.page_id}:${s.chunk_id}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Where a source leads: the wiki view of its page as it is today; an attachment's, the page it belongs to. */
export function pageHref(source: ChatSource): string {
  return `/hubs/${source.hub_id}/pages/${source.page_id}`;
}

/**
 * The sources an answer named, each with its number, each a link to the wiki view of its page. Two passages of one
 * attachment or page are two sources, except in an answer stored before answers named passages.
 */
export function SourceLinks({ sources }: { sources: ChatSource[] | null }) {
  if (!sources || sources.length === 0) return null;

  return (
    <div className="mt-3 flex flex-wrap gap-1.5">
      {mergeUnnumbered(sources).map((source) => (
        <SourcePopover key={`${source.source_type}-${source.page_id}-${source.chunk_id}`} source={source}>
          <SourceChip source={source} />
        </SourcePopover>
      ))}
    </div>
  );
}

const CHIP_CLASS = "inline-flex h-7 items-center gap-1.5 rounded-md border bg-white px-2 text-xs font-medium transition-colors";

/**
 * A source under an answer: its number and title, leading where the source leads, with a small dot beside the title
 * once its version is no longer current. A source whose page or attachment is deleted is lighter and leads nowhere.
 */
function SourceChip({ source }: { source: ChatSource }) {
  const label = (
    <>
      <SourceNumber number={source.number} gone={!!source.gone} />
      <Icon
        name={attachmentOf(source) ? "attach_file" : "description"}
        className={source.gone ? "text-[14px]" : "text-[14px] text-fg-muted"}
      />{" "}
      {source.title}
      {source.outdated && (
        <span
          role="img"
          aria-label="Changed since this answer"
          title="Changed since this answer"
          className="size-1.5 rounded-full bg-warning"
        />
      )}
    </>
  );
  if (source.gone) {
    return (
      <span tabIndex={0} className={`${CHIP_CLASS} cursor-default border-dashed border-line-strong text-fg-subtle`}>
        {label}
      </span>
    );
  }
  return (
    <Link href={pageHref(source)} className={`${CHIP_CLASS} border-line text-fg hover:border-line-strong hover:bg-surface-subtle`}>
      {label}
    </Link>
  );
}

const NUMBER_CLASS = "align-super text-[10px] font-semibold mx-px";

const NUMBER_LINK_CLASS = `${NUMBER_CLASS} text-accent hover:underline cursor-pointer`;

const GONE_NUMBER_CLASS = `${NUMBER_CLASS} text-fg-subtle cursor-default`;

const INVENTED_NUMBER_CLASS = `${NUMBER_CLASS} text-fg-subtle underline decoration-dotted underline-offset-2 cursor-help`;

/**
 * A passage number in an answer's text: a small link leading where its source under the answer leads; no link when
 * its source's page or attachment is deleted.
 */
function NumberLink({ source }: { source: ChatSource }) {
  return (
    <SourcePopover source={source}>
      {source.gone ? (
        <span tabIndex={0} className={GONE_NUMBER_CLASS}>
          {source.number}
        </span>
      ) : (
        <Link href={pageHref(source)} className={NUMBER_LINK_CLASS}>
          {source.number}
        </Link>
      )}
    </SourcePopover>
  );
}

/**
 * An invented passage number in an answer's text: set apart from passage numbers, muted with a dotted underline, and
 * not a link (GLOSSARY "Invented passage number").
 */
function InventedNumber({ n }: { n: number }) {
  return (
    <span
      role="note"
      title="Not in the documentation"
      aria-label={`${n}: Not in the documentation`}
      className={INVENTED_NUMBER_CLASS}
    >
      {n}
    </span>
  );
}

const PASSAGE_NUMBER = /\[(\d+)\]/g;

/** The mark of `[n]`: a number link when `n` names a source, else an invented passage number. */
function numberNode(n: number, numbers: Set<number>): RootContent {
  const label: Text = { type: "text", value: String(n) };
  const hProperties = numbers.has(n) ? { dataSource: n } : { dataInvented: n };
  return { type: "link", url: "", data: { hProperties }, children: [label] };
}

/** `text` with every `[N]` turned into its mark: a number link when `N` is one of `numbers`, else an invented one. */
function splitText(text: Text, numbers: Set<number>): RootContent[] {
  const out: RootContent[] = [];
  let last = 0;
  for (const m of text.value.matchAll(PASSAGE_NUMBER)) {
    if (m.index > last) out.push({ type: "text", value: text.value.slice(last, m.index) });
    out.push(numberNode(Number(m[1]), numbers));
    last = m.index + m[0].length;
  }
  if (last === 0) return [text];
  if (last < text.value.length) out.push({ type: "text", value: text.value.slice(last) });
  return out;
}

/**
 * What a complete answer's markdown needs for its passage numbers to be links: a remark plugin marking every `[N]`
 * outside code, and what renders the mark: a link when `N` names one of `sources`, else an invented passage number,
 * set apart. Only for an answer read for passage numbers, whose numbers naming no source are invented.
 */
export function sourceNumberLinks(sources: ChatSource[]): {
  remarkPlugin: () => (tree: Root, file: { value: unknown }) => void;
  components: Components;
} {
  const byNumber = new Map(sources.filter((s) => s.number != null).map((s) => [s.number as number, s]));
  const numbers = new Set(byNumber.keys());

  const remarkPlugin = () => (tree: Root, file: { value: unknown }) => {
    const markdown = String(file.value);
    const walk = (parent: { children: RootContent[] }) => {
      parent.children = parent.children.flatMap((node): RootContent[] => {
        if (node.type === "text") return splitText(node, numbers);
        if (node.type === "link" || node.type === "linkReference") {
          // `[N](x)` parses as a markdown link, and `[N]` as one when the answer gives `N` an address further down:
          // the number becomes a number link and the rest stays text.
          const start = node.position?.start.offset;
          const end = node.position?.end.offset;
          const raw = start != null && end != null ? markdown.slice(start, end) : "";
          const m = /^\[(\d+)\]/.exec(raw);
          if (m) {
            return [numberNode(Number(m[1]), numbers), { type: "text", value: raw.slice(m[0].length) }];
          }
          return [node];
        }
        if ("children" in node) walk(node as { children: RootContent[] });
        return [node];
      });
    };
    walk(tree);
  };

  const components: Components = {
    // The renderer hands this the marked links only; anything else in an answer is never a link (SR-06).
    a({ node, children }) {
      const source = byNumber.get(Number(node?.properties?.dataSource));
      if (node?.properties?.dataSource != null && source) return <NumberLink source={source} />;
      if (node?.properties?.dataInvented != null) return <InventedNumber n={Number(node.properties.dataInvented)} />;
      return <>{children as ReactNode}</>;
    },
  };

  return { remarkPlugin, components };
}
