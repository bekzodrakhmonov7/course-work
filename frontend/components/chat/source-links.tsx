"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import type { Components } from "react-markdown";
import type { Root, RootContent, Text } from "mdast";
import { describeError, type ChatSource } from "@/lib/api";
import { useAttachmentDownload } from "@/components/attachments";
import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";

/** The source's number, as the answer names it; nothing for an answer stored before answers named passages. */
function SourceNumber({ number }: { number?: number | null }) {
  if (number == null) return null;
  return <span className="font-semibold">{number}</span>;
}

/**
 * An answer stored before answers named passages kept every passage it was given: its sources are merged as they
 * were then, one chip per attachment. A numbered source is one passage the answer named and is never merged.
 */
function mergeUnnumbered(sources: ChatSource[]): ChatSource[] {
  const seen = new Set<string>();
  return sources.filter((s) => {
    if (s.number != null) return true;
    const key = s.attachment_id ? `attachment:${s.attachment_id}` : `page:${s.page_id}:${s.chunk_id}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function buildTextFragment(content: string): string {
  const raw = content.slice(0, 100).trim();
  if (!raw) return "";
  const lastSpace = raw.lastIndexOf(" ");
  const snippet = lastSpace > 50 ? raw.slice(0, lastSpace) : raw;
  return `#:~:text=${encodeURIComponent(snippet)}`;
}

/** Where a page source leads: the page, at the passage. */
function pageHref(source: ChatSource): string {
  return `/hubs/${source.hub_id}/pages/${source.page_id}${buildTextFragment(source.content)}`;
}

/** Downloads an attachment source through the Attachment module; `error` says why the last try failed. */
function useSourceDownload(source: ChatSource & { attachment_id: string }) {
  const download = useAttachmentDownload();
  const [error, setError] = useState("");
  const start = () => {
    setError("");
    download(source.hub_id, source.page_id, source.attachment_id, source.title).catch((err) => {
      setError(describeError(err, "Failed to download attachment"));
    });
  };
  return { error, start, title: error || `Download ${source.title}` };
}

function AttachmentSourceChip({ source }: { source: ChatSource & { attachment_id: string } }) {
  const { error, start, title } = useSourceDownload(source);

  return (
    <button
      onClick={start}
      title={title}
      className={cn(
        "inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors cursor-pointer",
        error
          ? "bg-[#FEF2F2] hover:bg-[#FEE2E2] text-[#B91C1C]"
          : "bg-[#F1F4FF] hover:bg-[#E2E8F0] text-[#2563EB]"
      )}
    >
      <Icon name={error ? "error" : "attach_file"} className="text-[13px]" />
      <SourceNumber number={source.number} /> {source.title}
    </button>
  );
}

/**
 * The sources an answer named, each with its number: page links, and attachment chips that download through the
 * Attachment module. Two passages of one attachment or page are two sources, except in an answer stored before
 * answers named passages.
 */
export function SourceLinks({ sources }: { sources: ChatSource[] | null }) {
  if (!sources || sources.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-2 mt-3">
      {mergeUnnumbered(sources).map((source) => {
        if (source.source_type === "attachment" && source.attachment_id) {
          return (
            <AttachmentSourceChip
              key={`attachment-${source.chunk_id}`}
              source={{ ...source, attachment_id: source.attachment_id }}
            />
          );
        }
        return (
          <Link
            key={`page-${source.page_id}-${source.chunk_id}`}
            href={pageHref(source)}
            className="inline-flex items-center gap-1.5 bg-[#F1F4FF] hover:bg-[#E2E8F0] text-[#2563EB] text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors"
          >
            <Icon name="description" className="text-[13px]" />
            <SourceNumber number={source.number} /> {source.title}
          </Link>
        );
      })}
    </div>
  );
}

const NUMBER_LINK_CLASS = "align-super text-[10px] font-semibold text-[#2563EB] hover:underline cursor-pointer mx-px";

function AttachmentNumber({ source }: { source: ChatSource & { attachment_id: string } }) {
  const { error, start, title } = useSourceDownload(source);
  return (
    <button type="button" onClick={start} title={title} className={cn(NUMBER_LINK_CLASS, error && "text-[#B91C1C]")}>
      {source.number}
    </button>
  );
}

/** A passage number in an answer's text: a small link leading where its source under the answer leads. */
function NumberLink({ source }: { source: ChatSource }) {
  if (source.source_type === "attachment" && source.attachment_id) {
    return <AttachmentNumber source={{ ...source, attachment_id: source.attachment_id }} />;
  }
  return (
    <Link href={pageHref(source)} className={NUMBER_LINK_CLASS}>
      {source.number}
    </Link>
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
      className="align-super text-[10px] font-semibold text-[#94A3B8] underline decoration-dotted underline-offset-2 cursor-help mx-px"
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
        if (node.type === "link") {
          // `[N](x)` parses as a markdown link: the number becomes a number link and the rest stays text.
          const start = node.position?.start.offset;
          const end = node.position?.end.offset;
          const raw = start != null && end != null ? markdown.slice(start, end) : "";
          const m = /^\[(\d+)\]/.exec(raw);
          if (m) {
            return [numberNode(Number(m[1]), numbers), { type: "text", value: raw.slice(m[0].length) }];
          }
          return [node];
        }
        if (node.type !== "linkReference" && "children" in node) walk(node as { children: RootContent[] });
        return [node];
      });
    };
    walk(tree);
  };

  const components: Components = {
    a({ node, children, ...props }) {
      const source = byNumber.get(Number(node?.properties?.dataSource));
      if (node?.properties?.dataSource != null && source) return <NumberLink source={source} />;
      if (node?.properties?.dataInvented != null) return <InventedNumber n={Number(node.properties.dataInvented)} />;
      return <a {...props}>{children as ReactNode}</a>;
    },
  };

  return { remarkPlugin, components };
}
