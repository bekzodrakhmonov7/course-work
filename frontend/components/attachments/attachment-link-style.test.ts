import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { ATTACHMENT_REF_PREFIX } from "./ref";

/**
 * The stylesheet recognises file attachment links by the attachment reference
 * prefix in `href`, because that is the only thing about such a link the
 * backend stores. This pins the CSS string to the constant in ref.ts.
 */
describe("attachment link styling", () => {
  const css = readFileSync(resolve(__dirname, "../../app/globals.css"), "utf8");

  it("selects attachment links by the reference prefix in href", () => {
    expect(css).toContain(`a[href^="${ATTACHMENT_REF_PREFIX}"]`);
  });

  it("relies on no class on anchors, since the backend keeps none on links", () => {
    // A class selector on an anchor would be dead in the reader.
    expect(css).not.toMatch(/(?:^|[\s,>+~])a\.[\w-]+/);
  });
});
