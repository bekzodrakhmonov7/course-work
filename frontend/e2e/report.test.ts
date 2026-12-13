import { describe, expect, it } from "vitest";
import { criterionOutcome, renderReport, type BrowserRun, type Run } from "./report";

const contrastFailure = {
  id: "color-contrast",
  help: "Elements must meet minimum color contrast ratio thresholds",
  impact: "serious",
  criteria: ["1.4.3"],
  targets: ["button.send"],
};

const imageAltFinding = {
  id: "image-alt",
  help: "Images must have alternative text",
  impact: "critical",
  criteria: ["1.1.1"],
  targets: ["img.logo"],
};

function browser(overrides: Partial<BrowserRun> = {}): BrowserRun {
  return {
    project: "chrome",
    browser: "Google Chrome",
    version: "142.0.7444.60",
    status: "passed",
    errors: [],
    axe: {
      version: "4.14.1",
      rules: [
        { id: "color-contrast", tags: ["wcag2aa", "wcag143"] },
        { id: "label", tags: ["wcag2a", "wcag412"] },
        { id: "image-alt", tags: ["wcag2a", "wcag111"] },
      ],
    },
    pages: [
      {
        page: "Sign in",
        url: "https://localhost/login",
        axe: { failures: [], findings: [] },
        checks: [
          { criterion: "1.4.10", ok: true, detail: "scrollWidth 320 <= clientWidth 320" },
          { criterion: "2.4.7", ok: true, detail: "6 elements" },
        ],
      },
    ],
    ...overrides,
  };
}

const run = (browsers: BrowserRun[]): Run => ({
  commit: "2555d35",
  date: "2026-11-25T17:00:00.000Z",
  baseUrl: "https://localhost",
  browsers,
});

describe("a criterion's outcome in one browser", () => {
  it("passes when its axe rules ran and its script checks held", () => {
    expect(criterionOutcome("1.4.3", browser())).toBe("pass");
    expect(criterionOutcome("1.4.10", browser())).toBe("pass");
  });

  it("fails on a violation of a rule tagged with it, or a script check of it that did not hold", () => {
    const failing = browser({
      pages: [
        {
          page: "Chat",
          url: "https://localhost/hubs/h/chat",
          axe: { failures: [contrastFailure], findings: [] },
          checks: [{ criterion: "1.4.10", ok: false, detail: "scrollWidth 512 > clientWidth 320" }],
        },
      ],
    });
    expect(criterionOutcome("1.4.3", failing)).toBe("fail");
    expect(criterionOutcome("1.4.10", failing)).toBe("fail");
  });

  it("names a rule once though axe reports it among both passes and violations", () => {
    const twice = browser();
    twice.axe!.rules.push({ id: "color-contrast", tags: ["wcag2aa", "wcag143"] });
    expect(renderReport(run([twice]))).toContain("| 1.4.3 Contrast (Minimum) | axe: color-contrast | pass |");
  });

  it("is left to the author for a criterion checked by hand, and not checked when nothing reached it", () => {
    expect(criterionOutcome("1.4.11", browser())).toBe("by hand");
    expect(criterionOutcome("2.4.3", browser())).toBe("not checked");
  });
});

describe("the report", () => {
  const firefox = browser({
    project: "firefox",
    browser: "Firefox (Playwright's build)",
    version: "144.0.2",
    status: "failed",
    certificateErrorsIgnored: true,
    errors: ["The answer has no reference to open."],
    pages: [
      {
        page: "Chat",
        url: "https://localhost/hubs/h/chat",
        axe: { failures: [contrastFailure], findings: [imageAltFinding] },
        checks: [],
      },
    ],
  });
  const text = renderReport(run([browser(), firefox]));

  it("names the commit and each browser with its version", () => {
    expect(text).toContain("2555d35");
    expect(text).toContain("| chrome | Google Chrome | 142.0.7444.60 | passed |");
    expect(text).toContain("| firefox | Firefox (Playwright's build) | 144.0.2 | failed |");
    expect(text).toContain("The answer has no reference to open.");
  });

  it("names the accessibility checker's version, tags and rules", () => {
    expect(text).toContain("axe-core 4.14.1");
    expect(text).toContain("wcag2a, wcag2aa, wcag21a, wcag21aa, wcag22aa");
    expect(text).toContain("label-content-name-mismatch");
    expect(text).toContain("color-contrast, image-alt, label");
  });

  it("maps every criterion to how it was checked, with its outcome in each browser", () => {
    expect(text).toContain("| 1.4.3 Contrast (Minimum) | axe: color-contrast | pass | fail |");
    expect(text).toMatch(/\| 1\.4\.10 Reflow \| script: at a window width of 320 CSS pixels[^|]*\| pass \| not checked \|/);
    expect(text).toContain("| 1.4.11 Non-text Contrast | by hand | by hand | by hand |");
  });

  it("gives the criteria checked by hand a table with an empty column for the author", () => {
    expect(text).toContain("| Criterion | Checked by hand |");
    expect(text).toContain("| 2.4.6 Headings and Labels |  |");
    expect(text).not.toContain("| 2.1.4 Character Key Shortcuts |  |");
  });

  it("says that the browsers which ignored certificate errors did not check the installation's certificate", () => {
    expect(text).toContain(
      "The browser tests did not check the installation's certificate (certificate errors ignored in: firefox); " +
        "the TLS configuration is checked separately."
    );
    expect(renderReport(run([browser()]))).not.toContain("did not check the installation's certificate");
  });

  it("lists failures and findings per page, the findings apart", () => {
    expect(text).toMatch(/Failures[\s\S]*color-contrast \(1\.4\.3\): .*button\.send/);
    expect(text).toMatch(/Findings[\s\S]*image-alt \(1\.1\.1\): .*img\.logo/);
  });
});
