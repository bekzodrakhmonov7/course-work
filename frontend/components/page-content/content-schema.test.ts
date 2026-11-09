import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it } from "vitest";
import { Editor } from "@tiptap/core";
import { editorExtensions, HEADING_LEVELS, sanitizeConfig } from "./content-schema";
import { renderPageHtml } from "./render-page-html";

let editor: Editor | null = null;

function makeEditor(): Editor {
  const element = document.createElement("div");
  document.body.appendChild(element);
  editor = new Editor({ element, extensions: editorExtensions(), content: "" });
  return editor;
}

afterEach(() => {
  editor?.destroy();
  editor = null;
  document.body.innerHTML = "";
});

/** Heading ids are the one thing the reader adds; everything else must come back as written. */
function withoutHeadingIds(html: string): string {
  return html.replace(/(<h[1-6]) id="[^"]*"/g, "$1");
}

/** Every kind of node the editor can produce, built through editor commands, not parsed HTML. */
const PRODUCED_BY_EDITOR: [string, (ed: Editor) => void][] = [
  ...HEADING_LEVELS.map(
    (level): [string, (ed: Editor) => void] => [
      `heading level ${level}`,
      (ed) => ed.chain().setContent("<p></p>").toggleHeading({ level }).insertContent("Title").run(),
    ]
  ),
  ["paragraph with bold, italic and inline code", (ed) =>
    ed
      .chain()
      .setContent("<p></p>")
      .insertContent([
        { type: "text", text: "a ", marks: [] },
        { type: "text", text: "bold", marks: [{ type: "bold" }] },
        { type: "text", text: " ", marks: [] },
        { type: "text", text: "italic", marks: [{ type: "italic" }] },
        { type: "text", text: " ", marks: [] },
        { type: "text", text: "code", marks: [{ type: "code" }] },
      ])
      .run()],
  ["link with href and title", (ed) =>
    ed
      .chain()
      .setContent("<p></p>")
      .insertContent({
        type: "text",
        text: "site",
        marks: [{ type: "link", attrs: { href: "https://example.test/a", title: "Example" } }],
      })
      .run()],
  ["attachment reference link", (ed) =>
    ed
      .chain()
      .setContent("<p></p>")
      .insertContent({
        type: "text",
        text: "report.pdf",
        marks: [{ type: "link", attrs: { href: "attachment:doc-1" } }],
      })
      .run()],
  ["mailto link", (ed) =>
    ed.chain().setContent("<p>mail</p>").selectAll().setLink({ href: "mailto:a@b.test" }).run()],
  ["bullet list", (ed) =>
    ed.chain().setContent("<p>one</p>").selectAll().toggleBulletList().run()],
  ["ordered list", (ed) =>
    ed.chain().setContent("<p>one</p>").selectAll().toggleOrderedList().run()],
  ["blockquote", (ed) =>
    ed.chain().setContent("<p>quoted</p>").selectAll().toggleBlockquote().run()],
  ["code block with a language class", (ed) =>
    ed.chain().setContent("<p></p>").setCodeBlock({ language: "ts" }).insertContent("const x = 1;").run()],
  ["hard break", (ed) =>
    ed.chain().setContent("<p>one</p>").focus("end").setHardBreak().insertContent("two").run()],
  ["image attachment reference with alt", (ed) =>
    ed.chain().setContent("<p></p>").setImage({ src: "attachment:img-1", alt: "shot.png" }).run()],
];

describe("content schema: what the editor produces, the reader shows unchanged", () => {
  it.each(PRODUCED_BY_EDITOR)("%s", (_name, build) => {
    const ed = makeEditor();
    build(ed);
    const produced = ed.getHTML();
    expect(produced).not.toBe("<p></p>");
    const { html } = renderPageHtml(produced);
    expect(withoutHeadingIds(html)).toBe(produced);
  });

  it("writes links with href and title only, as the sanitizers keep them", () => {
    const ed = makeEditor();
    ed.chain().setContent("<p>site</p>").selectAll().setLink({ href: "https://example.test" }).run();
    const produced = ed.getHTML();
    expect(produced).toContain('href="https://example.test"');
    expect(produced).not.toContain("target=");
    expect(produced).not.toContain("rel=");
  });

  it("refuses links whose scheme the sanitizers would drop", () => {
    const ed = makeEditor();
    const applied = ed.chain().setContent("<p>ftp</p>").selectAll().setLink({ href: "ftp://files.test/x" }).run();
    expect(applied).toBe(false);
    expect(ed.getHTML()).not.toContain("ftp://");
    expect(renderPageHtml('<p><a href="ftp://files.test/x">x</a></p>').html).not.toContain("ftp://");
  });
});

describe("content schema: formats outside the schema", () => {
  it("does not list deeper headings, rules, strike or underline", () => {
    for (const tag of ["h5", "h6", "hr", "s", "del", "strike", "u"]) {
      expect(sanitizeConfig.ALLOWED_TAGS).not.toContain(tag);
    }
  });

  it("the editor cannot hold them either, so nothing is lost on save", () => {
    const ed = makeEditor();
    ed.commands.setContent("<h5>deep</h5><hr><p><s>struck</s> <u>under</u></p>");
    const html = ed.getHTML();
    expect(html).toContain("deep");
    expect(html).toContain("struck");
    expect(html).not.toMatch(/<(h5|hr|s|u)[ >]/);
    expect(ed.commands.toggleStrike).toBeUndefined();
    expect(ed.commands.toggleUnderline).toBeUndefined();
    expect(ed.commands.setHorizontalRule).toBeUndefined();
  });
});
