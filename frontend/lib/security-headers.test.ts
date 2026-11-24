import { describe, expect, it } from "vitest";
import { apiOriginOutside, contentSecurityPolicy, fixedSecurityHeaders } from "./security-headers";

/** The policy as a map from each directive to the sources it names. */
function directives(policy: string): Record<string, string[]> {
  return Object.fromEntries(
    policy.split(";").map((directive) => {
      const [name, ...sources] = directive.trim().split(/\s+/);
      return [name, sources];
    }),
  );
}

describe("the content security policy of a page of the wiki (SR-06)", () => {
  const production = directives(contentSecurityPolicy({ nonce: "abc123", dev: false, apiOrigin: null }));

  it("loads content, images and fonts only from the wiki itself", () => {
    expect(production["default-src"]).toEqual(["'self'"]);
    expect(production["img-src"]).toEqual(["'self'", "blob:"]);
    expect(production["font-src"]).toEqual(["'self'"]);
    expect(production["object-src"]).toEqual(["'none'"]);
  });

  it("runs only the scripts the wiki marked for this page", () => {
    expect(production["script-src"]).toEqual(["'self'", "'nonce-abc123'", "'strict-dynamic'"]);
  });

  it("sends requests only to the wiki itself", () => {
    expect(production["connect-src"]).toEqual(["'self'"]);
    expect(production["form-action"]).toEqual(["'self'"]);
    expect(production["base-uri"]).toEqual(["'self'"]);
  });

  it("lets no other page show the wiki in a frame", () => {
    expect(production["frame-ancestors"]).toEqual(["'none'"]);
  });

  it("allows style attributes, which the icons and highlighted code use", () => {
    expect(production["style-src"]).toEqual(["'self'", "'unsafe-inline'"]);
  });

  it("names no host, no scheme but blob: for images, and nothing a development server needs", () => {
    const policy = contentSecurityPolicy({ nonce: "abc123", dev: false, apiOrigin: null });
    expect(policy).not.toMatch(/https?:|wss?:|data:|\*|unsafe-eval/);
    expect(policy.match(/[a-z]+:(?!\/)/g)).toEqual(["blob:"]);
  });

  it("lets requests reach the wiki's own API when it answers on another origin, and nothing else there", () => {
    const withApi = directives(
      contentSecurityPolicy({ nonce: "abc123", dev: false, apiOrigin: "http://localhost:8000" }),
    );
    expect(withApi["connect-src"]).toEqual(["'self'", "http://localhost:8000"]);
    expect({ ...withApi, "connect-src": production["connect-src"] }).toEqual(production);
  });

  it("gives a development server what it needs to reload the page, and only there", () => {
    const development = directives(contentSecurityPolicy({ nonce: "abc123", dev: true, apiOrigin: null }));
    expect(development["script-src"]).toEqual(["'self'", "'nonce-abc123'", "'strict-dynamic'", "'unsafe-eval'"]);
    expect(development["connect-src"]).toEqual(["'self'", "ws:"]);
    expect({
      ...development,
      "script-src": production["script-src"],
      "connect-src": production["connect-src"],
    }).toEqual(production);
  });
});

describe("the origin of the API as a page sees it (SR-06)", () => {
  it("is named when the API answers on another origin than the page", () => {
    expect(apiOriginOutside("http://localhost:8000", "http://localhost:3000")).toBe("http://localhost:8000");
    expect(apiOriginOutside("https://api.wiki.example/v1/", "https://wiki.example")).toBe("https://api.wiki.example");
  });

  it("is not named when the page and the API share an origin, or the address is not an absolute one", () => {
    expect(apiOriginOutside("https://wiki.example/api", "https://wiki.example")).toBeNull();
    expect(apiOriginOutside("/api", "https://wiki.example")).toBeNull();
  });

  it("is not named when the address is written without its scheme, which has no origin", () => {
    expect(apiOriginOutside("localhost:8000", "http://localhost:3000")).toBeNull();
    expect(apiOriginOutside("api.wiki.example:8000", "https://wiki.example")).toBeNull();
  });
});

describe("the headers every page is sent with (SR-06)", () => {
  it("forbid frames, guessing of content types, and telling other sites the address of a page", () => {
    expect(Object.fromEntries(fixedSecurityHeaders.map(({ key, value }) => [key, value]))).toEqual({
      "X-Frame-Options": "DENY",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "same-origin",
    });
  });
});
