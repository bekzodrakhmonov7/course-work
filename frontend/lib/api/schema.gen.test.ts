// @vitest-environment node
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// The types of the API are generated from the copy of its OpenAPI document kept beside them, which the backend's tests
// hold to the API itself (docs/adr/0025). Here: the generated file is what that copy gives now.
describe("schema.gen.ts", () => {
  it("is what openapi.json gives", () => {
    const here = path.resolve(__dirname);
    const cli = path.resolve(here, "../../node_modules/openapi-typescript/bin/cli.js");
    const generated = execFileSync(process.execPath, [cli, path.join(here, "openapi.json"), "--default-non-nullable", "false"], {
      encoding: "utf-8",
      stdio: ["ignore", "pipe", "ignore"],
    });

    expect(
      // A checkout may have turned its line ends into CRLF.
      generated === readFileSync(path.join(here, "schema.gen.ts"), "utf-8").replaceAll("\r\n", "\n"),
      "openapi.json has changed since schema.gen.ts was generated: run `npm run api:types`.",
    ).toBe(true);
  }, 30_000);
});
