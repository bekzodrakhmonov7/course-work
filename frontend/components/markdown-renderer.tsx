"use client";

import { createElement, useState, type ReactNode } from "react";
import ReactMarkdown, { type Components, type Options } from "react-markdown";
import type { Paragraph, Root, RootContent } from "mdast";
import remarkGfm from "remark-gfm";
import { PrismLight as SyntaxHighlighter } from "react-syntax-highlighter";
import tsx from "react-syntax-highlighter/dist/cjs/languages/prism/tsx";
import typescript from "react-syntax-highlighter/dist/cjs/languages/prism/typescript";
import javascript from "react-syntax-highlighter/dist/cjs/languages/prism/javascript";
import json from "react-syntax-highlighter/dist/cjs/languages/prism/json";
import python from "react-syntax-highlighter/dist/cjs/languages/prism/python";
import bash from "react-syntax-highlighter/dist/cjs/languages/prism/bash";
import sql from "react-syntax-highlighter/dist/cjs/languages/prism/sql";
import yaml from "react-syntax-highlighter/dist/cjs/languages/prism/yaml";
import markdown from "react-syntax-highlighter/dist/cjs/languages/prism/markdown";
import css from "react-syntax-highlighter/dist/cjs/languages/prism/css";
import html from "react-syntax-highlighter/dist/cjs/languages/prism/markup";
import { oneLight } from "react-syntax-highlighter/dist/cjs/styles/prism";
import { Icon } from "./ui/icon";

SyntaxHighlighter.registerLanguage("tsx", tsx);
SyntaxHighlighter.registerLanguage("typescript", typescript);
SyntaxHighlighter.registerLanguage("javascript", javascript);
SyntaxHighlighter.registerLanguage("json", json);
SyntaxHighlighter.registerLanguage("python", python);
SyntaxHighlighter.registerLanguage("bash", bash);
SyntaxHighlighter.registerLanguage("sql", sql);
SyntaxHighlighter.registerLanguage("yaml", yaml);
SyntaxHighlighter.registerLanguage("markdown", markdown);
SyntaxHighlighter.registerLanguage("css", css);
SyntaxHighlighter.registerLanguage("html", html);

interface CodeBlockProps {
  language: string;
  value: string;
}

function CodeBlock({ language, value }: CodeBlockProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore
    }
  };

  return (
    <div className="relative group my-2">
      <button
        onClick={handleCopy}
        className="absolute top-2 right-2 z-10 p-1.5 rounded-md bg-white/80 hover:bg-white border border-[#E2E8F0] shadow-sm opacity-0 group-hover:opacity-100 transition-opacity"
        title="Copy code"
      >
        <Icon
          name={copied ? "check" : "content_copy"}
          className={`text-[14px] ${copied ? "text-green-600" : "text-[#64748B]"}`}
        />
      </button>
      <SyntaxHighlighter
        language={language || "text"}
        style={oneLight}
        customStyle={{
          margin: 0,
          borderRadius: "8px",
          fontSize: "12px",
          lineHeight: "1.5",
          padding: "12px 16px",
          backgroundColor: "#F8FAFC",
          border: "1px solid #E2E8F0",
          maxHeight: "400px",
          overflow: "auto",
        }}
      >
        {value}
      </SyntaxHighlighter>
    </div>
  );
}

/**
 * The elements an answer is shown from, a small subset of markdown: paragraphs, emphasis, lists, headings, quotes,
 * code, tables, line breaks and rules. Anything else is not shown as an element, only its text. `a` is here for the
 * marks alone (see `MARKS`): it never reaches the reader as a link the answering model wrote (SR-06).
 */
const ALLOWED_ELEMENTS = [
  "p",
  "em",
  "strong",
  "del",
  "ul",
  "ol",
  "li",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
  "blockquote",
  "code",
  "pre",
  "table",
  "thead",
  "tbody",
  "tr",
  "th",
  "td",
  "br",
  "hr",
  "a",
];

/**
 * The marks a caller's plugin puts on a link it made itself, the one kind of link an answer may show: a passage
 * number, which leads where the answer's own source leads and not where the answering model wrote.
 *
 * The answering model cannot write a mark. A mark is a property a plugin sets on a node of the parsed text; nothing
 * the model writes in markdown sets one, and raw HTML such as `<a data-source="1">` is never parsed into elements,
 * only shown as text (SR-06).
 */
const MARKS = ["dataSource", "dataInvented"];

/** Whether properties, a plugin's on a parsed node or an element's, carry a mark. */
function isMarked(properties: unknown): boolean {
  if (properties == null || typeof properties !== "object") return false;
  return MARKS.some((mark) => (properties as Record<string, unknown>)[mark] != null);
}

type Parent = { children: RootContent[] };

/** `blocks` with `text` at the start of the first paragraph, or as a paragraph of its own when there is none. */
function startingWith(text: string, blocks: RootContent[]): RootContent[] {
  const [first, ...rest] = blocks;
  if (first?.type === "paragraph") {
    const paragraph: Paragraph = { ...first, children: [{ type: "text", value: text }, ...first.children] };
    return [paragraph, ...rest];
  }
  return [{ type: "paragraph", children: [{ type: "text", value: text.trimEnd() }] }, ...blocks];
}

/**
 * Runs after every other plugin and leaves nothing in an answer that the browser would load or follow (SR-06):
 * - an image is its alt text, and nothing when it has none;
 * - a link is its text, whether written inline, by reference, in angle brackets or as a bare address; only a marked
 *   link stays, without an address;
 * - a footnote is the text it was written as, with no link to or from it;
 * - a task list's box is `[x]` or `[ ]` as text.
 */
function safeSubset() {
  const walk = (parent: Parent) => {
    parent.children = parent.children.flatMap((node): RootContent[] => {
      if (node.type === "image" || node.type === "imageReference") {
        return node.alt ? [{ type: "text", value: node.alt }] : [];
      }
      if (node.type === "link" && isMarked(node.data?.hProperties)) {
        return [{ ...node, url: "", title: null }];
      }
      if (node.type === "link" || node.type === "linkReference") {
        walk(node);
        return node.children;
      }
      if (node.type === "footnoteReference") {
        return [{ type: "text", value: `[^${node.label ?? node.identifier}]` }];
      }
      if (node.type === "footnoteDefinition") {
        walk(node);
        return startingWith(`[^${node.label ?? node.identifier}]: `, node.children);
      }
      if (node.type === "listItem" && node.checked != null) {
        walk(node);
        const box = node.checked ? "[x] " : "[ ] ";
        return [{ ...node, checked: null, children: startingWith(box, node.children) as typeof node.children }];
      }
      if ("children" in node) walk(node as Parent);
      return [node];
    });
  };
  return (tree: Root) => walk(tree);
}

interface MarkdownRendererProps {
  content: string;
  /** Remark plugins run after GFM. An image or a link one of them adds is shown as text, unless it is a marked link. */
  remarkPlugins?: NonNullable<Options["remarkPlugins"]>;
  /**
   * Components that render elements of the subset beside the code blocks. `a` is given the marked links only, and
   * never an address; an `img` or any other element outside the subset is never rendered.
   */
  components?: Components;
}

/**
 * Text the answering model wrote, shown so that it cannot run code in the reader's browser or send anything out of
 * the wiki, whatever it says: only the subset of markdown in `ALLOWED_ELEMENTS`, no raw HTML, no image, and no link
 * but the marked ones. The rule is held here three times over, so no caller can undo it by what it passes: the
 * parsed text is cleaned after the caller's plugins, elements outside the subset are not rendered, and no address
 * the text carries is passed on to any element (SR-06).
 */
export function MarkdownRenderer({
  content,
  remarkPlugins = [],
  components,
}: MarkdownRendererProps) {
  const callersLink = components?.a;
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, ...remarkPlugins, safeSubset]}
      allowedElements={ALLOWED_ELEMENTS}
      unwrapDisallowed
      urlTransform={() => null}
      components={{
        ...components,
        a({ node, children }) {
          // A link without a mark is its text. A marked one is the caller's to show, and is given no address.
          if (!callersLink || !isMarked(node?.properties)) return <>{children as ReactNode}</>;
          return createElement(callersLink, { node, children });
        },
        code({ className, children, ...props }) {
          const match = /language-(\w+)/.exec(className || "");
          const value = String(children).replace(/\n$/, "");

          if (match) {
            return <CodeBlock language={match[1]} value={value} />;
          }

          return (
            <code
              className="bg-[#F1F4FF] text-[#2563EB] px-1.5 py-0.5 rounded text-[12px] font-mono"
              {...props}
            >
              {children}
            </code>
          );
        },
        pre({ children }) {
          return <>{children}</>;
        },
      }}
    >
      {content}
    </ReactMarkdown>
  );
}
