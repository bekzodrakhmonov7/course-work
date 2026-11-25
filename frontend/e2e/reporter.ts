import { execSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import type { Reporter, TestCase, TestResult } from "@playwright/test/reporter";
import { renderReport, type BrowserRun } from "./report";
import { baseUrl, reportDir } from "./settings";

/** The commit the tests ran on, said to have changes when the working tree has any. */
function commit(): string {
  try {
    const hash = execSync("git rev-parse HEAD", { encoding: "utf8" }).trim();
    const dirty = execSync("git status --porcelain", { encoding: "utf8" }).trim() !== "";
    return dirty ? `${hash} (with uncommitted changes)` : hash;
  } catch {
    return "unknown (not a git checkout)";
  }
}

const ANSI = /\u001b\[[0-9;]*m/g;

/**
 * Writes the report of a run: report.md, and run.json with the same in full, into WIKI_E2E_REPORT_DIR
 * (e2e-report/ when unset), relative to the folder the command runs in.
 */
export default class BrowserTestsReporter implements Reporter {
  private readonly browsers: BrowserRun[] = [];

  onTestEnd(test: TestCase, result: TestResult): void {
    const attached = result.attachments.find((a) => a.name === "browser-run");
    const found = attached?.body ? JSON.parse(attached.body.toString("utf8")) : null;
    this.browsers.push({
      project: test.parent.project()?.name ?? "",
      browser: found?.browser ?? "",
      version: found?.version ?? "",
      status: result.status,
      certificateErrorsIgnored: test.parent.project()?.use.ignoreHTTPSErrors === true,
      errors: result.errors.map((e) => (e.message ?? String(e.value ?? "")).replace(ANSI, "")),
      axe: found?.axe ?? null,
      pages: found?.pages ?? [],
    });
  }

  onEnd(): void {
    const run = { commit: commit(), date: new Date().toISOString(), baseUrl: baseUrl(), browsers: this.browsers };
    const dir = path.resolve(reportDir());
    mkdirSync(dir, { recursive: true });
    writeFileSync(path.join(dir, "report.md"), renderReport(run) + "\n");
    writeFileSync(path.join(dir, "run.json"), JSON.stringify(run, null, 2) + "\n");
    console.log(`The report of the browser tests: ${path.join(dir, "report.md")}`);
  }
}
