import { describe, expect, it } from "vitest";
import { checkFile, formatSize } from "./allow-list";

const file = (name: string, size = 10) => ({ name, size });

const NOT_ACCEPTED =
  "This type of file is not accepted. Accepted: pdf, docx, doc, xlsx, pptx, rtf, md, txt, csv, json, yaml, yml, png, jpg, jpeg, gif, webp.";

describe("checkFile", () => {
  it.each(["pdf", "docx", "doc", "xlsx", "pptx", "rtf", "md", "txt", "csv", "json", "yaml", "yml"])(
    "accepts a .%s file as a document, by its extension alone",
    (extension) => {
      expect(checkFile(file(`Tea.${extension.toUpperCase()}`))).toEqual({ ok: true, isImage: false });
    }
  );

  it.each(["png", "jpg", "jpeg", "gif", "webp"])("accepts a .%s file as an image", (extension) => {
    expect(checkFile(file(`pic.${extension}`))).toEqual({ ok: true, isImage: true });
  });

  it.each(["logo.svg", "page.html", "page.htm", "feed.xml", "archive.zip", "notes", ".txt", "notes."])(
    "refuses %s with the sentence the server says",
    (name) => {
      expect(checkFile(file(name))).toEqual({ ok: false, reason: NOT_ACCEPTED });
    }
  );

  it("does not judge the size: the limit is a setting only the server knows", () => {
    expect(checkFile(file("photo.png", 1024 * 1024 * 1024))).toEqual({ ok: true, isImage: true });
    expect(checkFile(file("scan.pdf", 1024 * 1024 * 1024))).toEqual({ ok: true, isImage: false });
  });
});

describe("formatSize", () => {
  it("picks a unit by magnitude", () => {
    expect(formatSize(512)).toBe("512 B");
    expect(formatSize(2048)).toBe("2.0 KB");
    expect(formatSize(10 * 1024 * 1024)).toBe("10.0 MB");
  });
});
