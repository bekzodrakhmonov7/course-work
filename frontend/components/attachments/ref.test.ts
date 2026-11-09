import { describe, expect, it } from "vitest";
import {
  ATTACHMENT_PROTOCOL,
  ATTACHMENT_REF_PREFIX,
  parseAttachmentRef,
  toAttachmentRef,
} from "./ref";

describe("attachment reference", () => {
  it("builds a reference from an attachment id", () => {
    expect(toAttachmentRef("att-1")).toBe("attachment:att-1");
    expect(toAttachmentRef({ id: "att-2" })).toBe("attachment:att-2");
  });

  it("exposes the protocol without and with the colon", () => {
    expect(ATTACHMENT_PROTOCOL).toBe("attachment");
    expect(ATTACHMENT_REF_PREFIX).toBe("attachment:");
  });

  it("parses the id back out of a reference", () => {
    expect(parseAttachmentRef("attachment:att-1")).toBe("att-1");
    expect(parseAttachmentRef(toAttachmentRef("att-9"))).toBe("att-9");
  });

  it("returns null for anything that is not a reference", () => {
    expect(parseAttachmentRef("https://example.test/a.png")).toBeNull();
    expect(parseAttachmentRef("attachment:")).toBeNull();
    expect(parseAttachmentRef("")).toBeNull();
    expect(parseAttachmentRef(null)).toBeNull();
    expect(parseAttachmentRef(undefined)).toBeNull();
  });
});
