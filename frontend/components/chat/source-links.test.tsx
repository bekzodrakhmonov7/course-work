import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import type { ChatSource } from "@/lib/api";
import { fakeChatSource } from "@/lib/api/fake";
import { MarkdownRenderer } from "@/components/markdown-renderer";
import { sourceNumberLinks } from "./source-links";

afterEach(cleanup);

/** An answer's text as the chat shows it once complete, read for the passage numbers of `sources`. */
function showAnswer(content: string, sources: ChatSource[] = [fakeChatSource({ hub_id: "hub-1", page_id: "page-1" })]) {
  const { remarkPlugin, components } = sourceNumberLinks(sources);
  return render(<MarkdownRenderer content={content} remarkPlugins={[remarkPlugin]} components={components} />)
    .container;
}

/** Where every link under `container` leads. */
function hrefs(container: HTMLElement): (string | null)[] {
  return Array.from(container.querySelectorAll("a")).map((a) => a.getAttribute("href"));
}

describe("the only links in an answer are its passage numbers (SR-06)", () => {
  it("shows a passage number naming a source as a link to the source's page", () => {
    const container = showAnswer("Hubs keep pages [1].");
    expect(hrefs(container)).toEqual(["/hubs/hub-1/pages/page-1"]);
    expect(container.querySelector("a")?.textContent).toBe("1");
  });

  it("shows a passage number naming no source as an invented number, not a link", () => {
    const container = showAnswer("Hubs keep pages [9].");
    expect(hrefs(container)).toEqual([]);
    const invented = container.querySelector('[role="note"]');
    expect(invented?.textContent).toBe("9");
    expect(invented?.getAttribute("title")).toBe("Not in the documentation");
  });

  it("shows a passage number written as a link as its number link, and the address as text", () => {
    const container = showAnswer("Hubs keep pages [1](https://evil.example/?d=secret).");
    expect(hrefs(container)).toEqual(["/hubs/hub-1/pages/page-1"]);
    expect(container.textContent).toBe("Hubs keep pages 1(https://evil.example/?d=secret).");
  });

  it("shows a passage number given an address further down as its number link, with no other link", () => {
    const container = showAnswer("Pages [1] and [9] and [1][there].\n\n[1]: https://evil.example/a\n[9]: https://evil.example/b\n[there]: https://evil.example/c");
    expect(hrefs(container)).toEqual(["/hubs/hub-1/pages/page-1", "/hubs/hub-1/pages/page-1"]);
    expect(container.querySelector('[role="note"]')?.textContent).toBe("9");
    expect(container.innerHTML).not.toContain("evil.example");
  });

  it("shows no image and no other link beside the passage numbers", () => {
    const container = showAnswer(
      "Pages [1] ![x](https://evil.example/p.png?d=secret) [more](https://evil.example/?d=secret) " +
        "<https://evil.example/a> www.evil.example [wiki](/hubs/other/pages/p) [^n]\n\n[^n]: note",
    );
    expect(hrefs(container)).toEqual(["/hubs/hub-1/pages/page-1"]);
    expect(container.querySelectorAll("img, input, [src], [srcset]")).toHaveLength(0);
    expect(container.textContent).toContain("x more https://evil.example/a www.evil.example wiki [^n]");
  });

  it("shows raw HTML carrying the mark of a passage number as text", () => {
    const container = showAnswer('<a data-source="1" href="https://evil.example">1</a> and <a data-invented="9">9</a>');
    expect(hrefs(container)).toEqual([]);
    expect(container.querySelector('[role="note"]')).toBeNull();
    expect(container.textContent).toContain('<a data-source="1" href="https://evil.example">');
  });

  it("shows the number of a source whose page is deleted without a link", () => {
    const container = showAnswer("Pages [1].", [fakeChatSource({ gone: "page" })]);
    expect(hrefs(container)).toEqual([]);
    expect(container.textContent).toBe("Pages 1.");
  });
});
