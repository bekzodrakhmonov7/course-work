import { describe, expect, it } from "vitest";
import { containerCommand } from "./firefox-in-container";

describe("what the browsers' container runs", () => {
  it("is Playwright's browser server of the tests' own version", () => {
    expect(containerCommand("1.2.3", 9333, false)).toEqual([
      "npx", "-y", "playwright@1.2.3", "run-server", "--port", "9333", "--host", "0.0.0.0",
    ]);
  });

  it("installs the stable Microsoft Edge first when Edge runs there, and starts the server only if that worked", () => {
    expect(containerCommand("1.2.3", 9333, true)).toEqual([
      "sh", "-c",
      "npx -y playwright@1.2.3 install msedge && exec npx -y playwright@1.2.3 run-server --port 9333 --host 0.0.0.0",
    ]);
  });
});
