import { describe, expect, it } from "vitest";
import { stripTrailingEmptyParagraphs } from "./content-html";

describe("stripTrailingEmptyParagraphs", () => {
  it("drops the empty paragraph Tiptap keeps after the last block", () => {
    expect(stripTrailingEmptyParagraphs("<h2>Title</h2><p>Text</p><p></p>")).toBe("<h2>Title</h2><p>Text</p>");
    expect(stripTrailingEmptyParagraphs('<ul><li><p>a</p></li></ul><p><br class="ProseMirror-trailingBreak"></p>')).toBe(
      "<ul><li><p>a</p></li></ul>"
    );
  });

  it("drops several in a row but keeps empty paragraphs in the middle", () => {
    expect(stripTrailingEmptyParagraphs("<p>a</p><p></p><p>b</p><p></p><p></p>")).toBe("<p>a</p><p></p><p>b</p>");
  });

  it("leaves content that already ends in text alone", () => {
    expect(stripTrailingEmptyParagraphs("<p>a</p>")).toBe("<p>a</p>");
    expect(stripTrailingEmptyParagraphs("")).toBe("");
  });

  it("turns a document of only empty paragraphs into an empty string", () => {
    expect(stripTrailingEmptyParagraphs("<p></p>")).toBe("");
  });
});
