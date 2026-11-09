import { afterEach, describe, expect, it, vi } from "vitest";
import { plainTextPreview, renderPageHtml } from "./render-page-html";

function headings(html: string): { tag: string; id: string | null }[] {
  const root = document.createElement("div");
  root.innerHTML = html;
  return Array.from(root.querySelectorAll("h1,h2,h3,h4,h5,h6")).map((h) => ({
    tag: h.tagName.toLowerCase(),
    id: h.getAttribute("id"),
  }));
}

describe("renderPageHtml", () => {
  it("gives every heading an id that the TOC entry points at", () => {
    const { html, toc } = renderPageHtml("<h1>Overview</h1><p>x</p><h2>Getting Started</h2><h3>Install It</h3>");
    expect(headings(html)).toEqual([
      { tag: "h1", id: "overview" },
      { tag: "h2", id: "getting-started" },
      { tag: "h3", id: "install-it" },
    ]);
    expect(toc).toEqual([
      { id: "overview", text: "Overview", level: 1 },
      { id: "getting-started", text: "Getting Started", level: 2 },
      { id: "install-it", text: "Install It", level: 3 },
    ]);
  });

  it("gives duplicate headings distinct ids in document order", () => {
    const { html, toc } = renderPageHtml("<h2>Notes</h2><h2>Notes</h2><h2>Notes</h2>");
    expect(headings(html).map((h) => h.id)).toEqual(["notes", "notes-2", "notes-3"]);
    expect(toc.map((t) => t.id)).toEqual(["notes", "notes-2", "notes-3"]);
  });

  it("never collides with a heading whose text already looks de-duplicated", () => {
    const { toc } = renderPageHtml("<h2>Notes</h2><h2>Notes 2</h2><h2>Notes</h2>");
    expect(toc.map((t) => t.id)).toEqual(["notes", "notes-2", "notes-3"]);
  });

  it("flattens inline tags inside a heading to its text", () => {
    const { toc } = renderPageHtml('<h2>Use <strong>the</strong> <a href="https://x.test">API</a>, <em>quickly</em></h2>');
    expect(toc).toEqual([{ id: "use-the-api-quickly", text: "Use the API, quickly", level: 2 }]);
  });

  it("keeps non-Latin letters in the slug", () => {
    const { toc } = renderPageHtml("<h2>Введение в систему</h2><h3>Ünïcode & more!</h3>");
    expect(toc.map((t) => t.id)).toEqual(["введение-в-систему", "ünïcode-more"]);
  });

  it("falls back to a positional id for a heading without text", () => {
    const { toc } = renderPageHtml("<h2>First</h2><h2></h2><h2>***</h2>");
    expect(toc.map((t) => t.id)).toEqual(["first", "section-2", "section-3"]);
  });

  it("replaces any id stored in the content with its own", () => {
    const { html, toc } = renderPageHtml('<h2 id="evil" onclick="x()">Title</h2>');
    expect(headings(html)).toEqual([{ tag: "h2", id: "title" }]);
    expect(html).not.toContain("onclick");
    expect(toc[0].id).toBe("title");
  });

  it("removes dangerous markup", () => {
    const { html } = renderPageHtml(
      '<p>ok</p><script>alert(1)</script><img src="x" onerror="alert(1)"><a href="javascript:alert(1)">bad</a><iframe src="https://x.test"></iframe>'
    );
    expect(html).toContain("<p>ok</p>");
    expect(html).not.toContain("script");
    expect(html).not.toContain("onerror");
    expect(html).not.toContain("javascript:");
    expect(html).not.toContain("iframe");
  });

  it("keeps attachment references", () => {
    const { html } = renderPageHtml(
      '<p><img src="attachment:att-1" alt="shot"></p><p><a href="attachment:att-2" class="file-attachment">report.pdf</a></p>'
    );
    expect(html).toContain('src="attachment:att-1"');
    expect(html).toContain('href="attachment:att-2"');
    expect(html).toContain('class="file-attachment"');
  });

  it("ignores heading levels the content model does not allow", () => {
    const { html, toc } = renderPageHtml("<h4>Deep</h4><h5>Deeper</h5>");
    expect(toc).toEqual([{ id: "deep", text: "Deep", level: 4 }]);
    expect(html).not.toContain("<h5");
    expect(html).toContain("Deeper");
  });

  it("keeps relative links", () => {
    const { html } = renderPageHtml('<p><a href="docs/intro">guide</a> <a href="page2">next</a> <a href="../up">up</a></p>');
    expect(html).toContain('href="docs/intro"');
    expect(html).toContain('href="page2"');
    expect(html).toContain('href="../up"');
  });

  it("returns empty output for empty content", () => {
    expect(renderPageHtml("")).toEqual({ html: "", toc: [] });
  });

  describe("without a DOM", () => {
    afterEach(() => vi.unstubAllGlobals());

    it("renders nothing rather than the unsanitised input", () => {
      vi.stubGlobal("document", undefined);
      expect(renderPageHtml("<p>x</p><script>1</script>")).toEqual({ html: "", toc: [] });
      expect(plainTextPreview("<p>x</p>", 10)).toBe("");
    });
  });
});

describe("plainTextPreview", () => {
  it("strips tags, decodes entities and collapses whitespace", () => {
    expect(plainTextPreview("<h1>Tom &amp; Jerry</h1>\n<p>  run   <em>fast</em>.</p>", 120)).toBe("Tom & Jerry run fast.");
  });

  it("separates adjacent blocks with a space", () => {
    expect(plainTextPreview("<h1>Overview</h1><p>Intro.</p><ul><li>a</li><li>b</li></ul>", 120)).toBe("Overview Intro. a b");
  });

  it("truncates at the limit with an ellipsis", () => {
    expect(plainTextPreview("<p>abcdefghij</p>", 5)).toBe("abcde…");
    expect(plainTextPreview("<p>abcde</p>", 5)).toBe("abcde");
  });

  it("drops markup that is not allowed", () => {
    expect(plainTextPreview("<p>safe</p><script>alert(1)</script>", 50)).toBe("safe");
  });
});
