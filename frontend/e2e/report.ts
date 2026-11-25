import { AXE_TAGS, CRITERIA, ENABLED_RULES, criteriaOfTags, type ClassifiedViolation } from "./criteria";

/** One check the script made of a criterion on one page. */
export interface ScriptCheck {
  criterion: string;
  ok: boolean;
  detail: string;
}

/** What the tests found on one page of the flows. */
export interface PageCheck {
  page: string;
  url: string;
  axe: { failures: ClassifiedViolation[]; findings: ClassifiedViolation[] };
  checks: ScriptCheck[];
}

/** The flows in one browser. */
export interface BrowserRun {
  /** Playwright's project. */
  project: string;
  browser: string;
  version: string;
  status: string;
  /** Ran with the browser's certificate errors ignored (Firefox and the demonstration's authority). */
  certificateErrorsIgnored?: boolean;
  errors: string[];
  /** The accessibility checker as it ran; null when it never ran. */
  axe: { version: string; rules: { id: string; tags: string[] }[] } | null;
  pages: PageCheck[];
}

export interface Run {
  commit: string;
  date: string;
  baseUrl: string;
  browsers: BrowserRun[];
}

export type Outcome = "pass" | "fail" | "by hand" | "not checked";

function axeRulesOf(criterion: string, run: BrowserRun): string[] {
  const ids = (run.axe?.rules ?? []).filter((r) => criteriaOfTags(r.tags).includes(criterion)).map((r) => r.id);
  return [...new Set(ids)].sort();
}

/**
 * A criterion in one browser: failed by a violation of an axe rule tagged with it or a script check of it that did
 * not hold; passed when an axe rule of it ran or a script check of it was made; else not checked.
 */
export function criterionOutcome(criterion: string, run: BrowserRun): Outcome {
  if (CRITERIA.find((c) => c.id === criterion)?.byHand) return "by hand";
  const checks = run.pages.flatMap((p) => p.checks).filter((c) => c.criterion === criterion);
  const violated = run.pages.some((p) => p.axe.failures.some((v) => v.criteria.includes(criterion)));
  if (violated || checks.some((c) => !c.ok)) return "fail";
  if (checks.length > 0 || axeRulesOf(criterion, run).length > 0) return "pass";
  return "not checked";
}

function howChecked(criterion: (typeof CRITERIA)[number], run: BrowserRun | undefined): string {
  if (criterion.byHand) return "by hand";
  const ways: string[] = [];
  const rules = run ? axeRulesOf(criterion.id, run) : [];
  if (rules.length > 0) ways.push(`axe: ${rules.join(", ")}`);
  if (criterion.script) ways.push(`script: ${criterion.script}`);
  return ways.join("; ") || "no axe rule ran";
}

function row(cells: string[]): string {
  return `| ${cells.join(" | ")} |`;
}

function violationLine(v: ClassifiedViolation): string {
  const criteria = v.criteria.length > 0 ? ` (${v.criteria.join(", ")})` : "";
  return `  - ${v.id}${criteria}: ${v.help}; on ${v.targets.join(", ") || "the page"}`;
}

/** The report of a run of the browser tests, as Markdown. */
export function renderReport(run: Run): string {
  const withAxe = run.browsers.find((b) => b.axe !== null);
  const lines: string[] = [
    "# Browser tests of the core flows",
    "",
    `Commit ${run.commit}, run ${run.date}, against ${run.baseUrl}.`,
    "",
    "The flows: sign in, open a hub, read a page, ask a question, open a reference, sign out; done by keyboard alone,",
    "with the accessibility checker and the script's checks on each page of the flows.",
    "",
    "## Browsers",
    "",
    row(["Project", "Browser", "Version", "Result"]),
    row(["---", "---", "---", "---"]),
    ...run.browsers.map((b) => row([b.project, b.browser, b.version, b.status])),
    "",
  ];
  const unchecked = run.browsers.filter((b) => b.certificateErrorsIgnored).map((b) => b.project);
  if (unchecked.length > 0) {
    lines.push(
      `The browser tests did not check the installation's certificate (certificate errors ignored in: ` +
        `${unchecked.join(", ")}); the TLS configuration is checked separately.`,
      ""
    );
  }
  for (const b of run.browsers.filter((b) => b.errors.length > 0)) {
    lines.push(`Errors in ${b.project}:`, "", ...b.errors.map((e) => "    " + e.split("\n").join("\n    ")), "");
  }

  lines.push(
    "## The accessibility checker",
    "",
    withAxe ? `axe-core ${withAxe.axe!.version}.` : "axe-core did not run.",
    "",
    `Tags: ${AXE_TAGS.join(", ")}. Enabled by name: ${ENABLED_RULES.join(", ")}.`,
    "",
    `Rules run: ${withAxe ? [...new Set(withAxe.axe!.rules.map((r) => r.id))].sort().join(", ") : "none"}.`,
    "",
    "A violation of a rule tagged with a criterion of NFR-07 fails the test; any other is a finding.",
    "",
    "## The criteria of NFR-07",
    "",
    row(["Criterion", "How checked", ...run.browsers.map((b) => b.project)]),
    row(["---", "---", ...run.browsers.map(() => "---")]),
    ...CRITERIA.map((c) =>
      row([`${c.id} ${c.name}`, howChecked(c, withAxe), ...run.browsers.map((b) => criterionOutcome(c.id, b))])
    ),
    "",
    "## Checked by hand",
    "",
    row(["Criterion", "Checked by hand"]),
    row(["---", "---"]),
    ...CRITERIA.filter((c) => c.byHand).map((c) => row([`${c.id} ${c.name}`, ""])),
    "",
    ""
  );

  for (const b of run.browsers) {
    lines.push(`## ${b.project}: page by page`, "");
    for (const p of b.pages) {
      lines.push(`### ${p.page}`, "", p.url, "");
      lines.push(`- Failures: ${p.axe.failures.length === 0 ? "none" : ""}`, ...p.axe.failures.map(violationLine));
      lines.push(`- Findings: ${p.axe.findings.length === 0 ? "none" : ""}`, ...p.axe.findings.map(violationLine));
      for (const c of p.checks) lines.push(`- ${c.criterion} ${c.ok ? "holds" : "FAILS"}: ${c.detail}`);
      lines.push("");
    }
  }
  return lines.join("\n");
}
