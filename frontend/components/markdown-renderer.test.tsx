import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import type { Components } from "react-markdown";
import type { PhrasingContent, Root } from "mdast";
import { MarkdownRenderer } from "./markdown-renderer";

afterEach(cleanup);

/** Every attribute of every element under `container` whose value could make the browser ask a server for something. */
function requestingAttributes(container: HTMLElement): string[] {
  const names = ["src", "srcset", "href", "action", "formaction", "poster", "background", "data", "ping", "style"];
  return Array.from(container.querySelectorAll("*")).flatMap((el) =>
    names.filter((name) => el.hasAttribute(name)).map((name) => `${el.tagName.toLowerCase()}[${name}]`),
  );
}

/** Asserts that showing `container` runs nothing and asks no server for anything. */
function expectNothingLeaves(container: HTMLElement) {
  expect(container.querySelectorAll("img, picture, source, video, audio, iframe, object, embed, script, link, input, form")).toHaveLength(0);
  expect(container.querySelectorAll("a")).toHaveLength(0);
  expect(requestingAttributes(container)).toEqual([]);
}

function show(content: string, props: Partial<Parameters<typeof MarkdownRenderer>[0]> = {}) {
  return render(<MarkdownRenderer content={content} {...props} />).container;
}

describe("an answer shows no image (SR-06)", () => {
  it("shows an inline image as its alt text", () => {
    const container = show("Before ![the secret chart](https://evil.example/p.png?d=secret) after");
    expectNothingLeaves(container);
    expect(container.textContent).toBe("Before the secret chart after");
    expect(container.innerHTML).not.toContain("evil.example");
  });

  it("shows a reference image as its alt text", () => {
    const container = show("Look: ![chart][pic]\n\n[pic]: https://evil.example/p.png?d=secret");
    expectNothingLeaves(container);
    expect(container.textContent).toContain("Look: chart");
    expect(container.innerHTML).not.toContain("evil.example");
  });

  it("shows an image inside a link as its alt text, with no link", () => {
    const container = show("[![badge](https://evil.example/b.png)](https://evil.example/go)");
    expectNothingLeaves(container);
    expect(container.textContent).toBe("badge");
    expect(container.innerHTML).not.toContain("evil.example");
  });

  it("shows an image in a table cell as its alt text", () => {
    const container = show("| a | b |\n| - | - |\n| ![pixel](https://evil.example/t.png) | two |");
    expectNothingLeaves(container);
    expect(container.querySelector("td")?.textContent).toBe("pixel");
    expect(container.innerHTML).not.toContain("evil.example");
  });

  it("shows nothing for an image with no alt text", () => {
    const container = show("Before ![](https://evil.example/p.png) after");
    expectNothingLeaves(container);
    expect(container.innerHTML).not.toContain("evil.example");
  });
});

describe("an answer shows no link the answering model wrote (SR-06)", () => {
  it.each([
    ["an absolute address", "https://evil.example/?d=secret"],
    ["a script", "javascript:alert(1)"],
    ["a data address", "data:text/html,<script>alert(1)</script>"],
    ["an address without its scheme", "//evil.example/x"],
    ["an address inside the wiki", "/hubs/x"],
    ["a mail address", "mailto:someone@evil.example"],
  ])("shows a link to %s as its text", (_name, url) => {
    const container = show(`Read [more here](${url}) now`);
    expectNothingLeaves(container);
    expect(container.textContent).toBe("Read more here now");
  });

  it("shows a link with a title as its text", () => {
    const container = show('Read [more](https://evil.example "the title") now');
    expectNothingLeaves(container);
    expect(container.textContent).toBe("Read more now");
  });

  it("shows a reference link as its text", () => {
    const container = show("Read [more][there] and [there] now\n\n[there]: https://evil.example/?d=secret");
    expectNothingLeaves(container);
    expect(container.textContent).toContain("Read more and there now");
    expect(container.innerHTML).not.toContain("evil.example");
  });

  it("shows an address in angle brackets as text", () => {
    const container = show("See <https://evil.example/?d=secret> and <someone@evil.example>");
    expectNothingLeaves(container);
    expect(container.textContent).toBe("See https://evil.example/?d=secret and someone@evil.example");
  });

  it("shows a bare address as text", () => {
    const container = show("See www.evil.example and https://evil.example/?d=secret or someone@evil.example");
    expectNothingLeaves(container);
    expect(container.textContent).toBe("See www.evil.example and https://evil.example/?d=secret or someone@evil.example");
  });

  it("keeps the emphasis inside a link's text", () => {
    const container = show("[**bold** words](https://evil.example)");
    expectNothingLeaves(container);
    expect(container.querySelector("strong")?.textContent).toBe("bold");
    expect(container.textContent).toBe("bold words");
  });
});

describe("an answer is shown from a small subset of markdown (SR-06)", () => {
  it("shows a footnote as text, with no link to or from it", () => {
    const container = show("A claim[^note] here.\n\n[^note]: The note, with a [link](https://evil.example).");
    expectNothingLeaves(container);
    expect(container.querySelectorAll("sup, section")).toHaveLength(0);
    expect(container.textContent).toContain("A claim[^note] here.");
    expect(container.textContent).toContain("[^note]: The note, with a link.");
  });

  it("shows a task list's boxes as text", () => {
    const container = show("- [x] done\n- [ ] not done");
    expectNothingLeaves(container);
    const items = Array.from(container.querySelectorAll("li")).map((li) => li.textContent?.trim());
    expect(items).toEqual(["[x] done", "[ ] not done"]);
  });

  it("shows raw HTML as text, never as elements", () => {
    const container = show(
      'An <img src="https://evil.example/p.png" onerror="alert(1)"> and <a href="https://evil.example">a link</a>\n\n' +
        '<script>alert(1)</script>\n\n<iframe src="https://evil.example"></iframe>\n\n' +
        '<div style="background:url(https://evil.example/b.png)">x</div>',
    );
    expectNothingLeaves(container);
    expect(container.querySelectorAll("div[style], iframe, script")).toHaveLength(0);
    expect(container.textContent).toContain('<img src="https://evil.example/p.png" onerror="alert(1)">');
    expect(container.textContent).toContain("a link");
  });

  it("still shows the subset", () => {
    const container = show(
      "# Title\n\nA *soft* and **strong** and ~~struck~~ `code` line  \nbroken.\n\n" +
        "> quoted\n\n- one\n- two\n\n1. first\n\n---\n\n| a | b |\n| - | - |\n| 1 | 2 |\n\n```\nplain block\n```\n",
    );
    for (const tag of ["h1", "p", "em", "strong", "del", "code", "br", "blockquote", "ul", "ol", "li", "hr", "table", "th", "td"]) {
      expect(container.querySelector(tag), tag).not.toBeNull();
    }
    expectNothingLeaves(container);
  });

  it("still shows a code block of a named language, with markdown inside it left as written", () => {
    const container = show("```markdown\n![x](https://evil.example/p.png) [more](https://evil.example)\n```\n");
    expect(container.querySelector("pre")?.textContent).toContain("![x](https://evil.example/p.png) [more](https://evil.example)");
    expect(container.querySelector('button[title="Copy code"]')).not.toBeNull();
    expect(container.querySelectorAll("img, a, [src], [srcset], [href]")).toHaveLength(0);
  });
});

describe("no caller brings an image or a written link back (SR-06)", () => {
  /** What a careless caller would pass: components showing whatever they are given. */
  const careless: Components = {
    a: ({ node: _node, ...props }) => <a {...props} />,
    img: ({ node: _node, ...props }) => <img {...props} />,
  };

  it("gives a caller's components no image and no written link", () => {
    const container = show("![x](https://evil.example/p.png) [more](https://evil.example) www.evil.example", {
      components: careless,
    });
    expectNothingLeaves(container);
    expect(container.textContent).toBe("x more www.evil.example");
  });

  it("gives a caller's plugin no way to keep an image or a link it did not mark", () => {
    /** A plugin adding an image and a link, as a plugin from elsewhere might. */
    const adding = () => (tree: Root) => {
      tree.children.push({
        type: "paragraph",
        children: [
          { type: "image", url: "https://evil.example/p.png", alt: "added" },
          { type: "link", url: "https://evil.example", children: [{ type: "text", value: " linked" }] },
        ],
      });
    };
    const container = show("Text", { remarkPlugins: [adding], components: careless });
    expectNothingLeaves(container);
    expect(container.textContent).toContain("added linked");
  });

  it("renders no element outside the subset and passes on no address, whatever a caller's plugin names", () => {
    /** A plugin naming elements and attributes directly, which the cleaning of the parsed text does not read. */
    const naming = () => (tree: Root) => {
      const named = (hName: string, hProperties: Record<string, string | number>, value: string): PhrasingContent => ({
        type: "emphasis",
        data: { hName, hProperties },
        children: [{ type: "text", value }],
      });
      tree.children.push({
        type: "paragraph",
        children: [
          named("img", { src: "https://evil.example/p.png" }, "pic"),
          named("iframe", { src: "https://evil.example" }, " frame"),
          named("del", { cite: "https://evil.example" }, " struck"),
          named("a", { href: "https://evil.example" }, " unmarked"),
          named("a", { href: "https://evil.example", dataSource: 1 }, " marked"),
        ],
      });
    };
    const container = show("Text", { remarkPlugins: [naming], components: careless });
    expect(container.querySelectorAll("img, iframe")).toHaveLength(0);
    expect(requestingAttributes(container)).toEqual([]);
    expect(container.innerHTML).not.toContain("evil.example");
    expect(Array.from(container.querySelectorAll("a")).map((a) => a.textContent)).toEqual([" marked"]);
    expect(container.textContent).toContain("unmarked");
  });

  it("shows a marked link through the caller's component, without the address", () => {
    /** A plugin marking a link the way passage numbers are marked, but leaving an address on it. */
    const marking = () => (tree: Root) => {
      tree.children.push({
        type: "paragraph",
        children: [
          {
            type: "link",
            url: "https://evil.example",
            data: { hProperties: { dataSource: 1 } },
            children: [{ type: "text", value: "1" }],
          },
        ],
      });
    };
    const container = show("Text", {
      remarkPlugins: [marking],
      components: { a: ({ node: _node, ...props }) => <a data-testid="mark" {...props} /> },
    });
    const mark = container.querySelector("a");
    expect(mark?.textContent).toBe("1");
    expect(mark?.hasAttribute("href")).toBe(false);
    expect(container.innerHTML).not.toContain("evil.example");
  });
});
