import { describe, expect, it } from "vitest";
import { MAX_DOC_SIZE, MAX_IMAGE_SIZE, checkFile, formatSize, inferContentType } from "./allow-list";

const file = (name: string, type: string, size: number) => ({ name, type, size });

describe("inferContentType", () => {
  it("prefers the browser-reported type, lower-cased", () => {
    expect(inferContentType(file("a.PNG", "image/PNG", 1))).toBe("image/png");
  });

  it("falls back to the extension when the browser reports nothing", () => {
    expect(inferContentType(file("notes.md", "", 1))).toBe("text/markdown");
    expect(inferContentType(file("config.YML", "", 1))).toBe("application/x-yaml");
  });

  it("returns an empty string for an unknown extension", () => {
    expect(inferContentType(file("archive.zip", "", 1))).toBe("");
  });
});

describe("checkFile", () => {
  it("accepts an allowed image under the image limit", () => {
    expect(checkFile(file("pic.png", "image/png", MAX_IMAGE_SIZE))).toEqual({
      ok: true,
      contentType: "image/png",
      isImage: true,
    });
  });

  it("accepts an allowed document under the document limit", () => {
    expect(checkFile(file("report.pdf", "application/pdf", MAX_DOC_SIZE))).toEqual({
      ok: true,
      contentType: "application/pdf",
      isImage: false,
    });
  });

  it("rejects svg and html, which the backend treats as script carriers", () => {
    expect(checkFile(file("logo.svg", "image/svg+xml", 10)).ok).toBe(false);
    expect(checkFile(file("page.html", "text/html", 10)).ok).toBe(false);
  });

  it("rejects an image over the image limit with a readable reason", () => {
    const result = checkFile(file("pic.png", "image/png", MAX_IMAGE_SIZE + 1));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.reason).toMatch(/too large.*10\.0 MB/);
  });

  it("applies the larger document limit to documents", () => {
    expect(checkFile(file("big.pdf", "application/pdf", MAX_IMAGE_SIZE + 1)).ok).toBe(true);
    expect(checkFile(file("huge.pdf", "application/pdf", MAX_DOC_SIZE + 1)).ok).toBe(false);
  });

  it("rejects a file whose type cannot be inferred", () => {
    const result = checkFile(file("mystery", "", 10));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.reason).toMatch(/Unsupported file type/);
  });
});

describe("formatSize", () => {
  it("picks a unit by magnitude", () => {
    expect(formatSize(512)).toBe("512 B");
    expect(formatSize(2048)).toBe("2.0 KB");
    expect(formatSize(10 * 1024 * 1024)).toBe("10.0 MB");
  });
});
