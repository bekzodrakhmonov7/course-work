import { spawn, spawnSync } from "node:child_process";
import { connect } from "node:net";
import path from "node:path";

/**
 * Firefox for the browser tests on Windows, where Playwright's Windows build of Firefox would not open the
 * demonstration: Playwright's Linux Firefox in WSL 2 on the same computer, behind Playwright's browser server, which
 * the tests reach as ws://127.0.0.1:<port>/. The WSL distribution is prepared once by e2e/wsl/setup.sh.
 */

/** How long the server may take to start. */
const START_WAIT_MS = 60_000;

function listening(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = connect(port, "127.0.0.1");
    socket.once("connect", () => (socket.destroy(), resolve(true)));
    socket.once("error", () => resolve(false));
  });
}

/** Starts the server in the distribution; resolves with what stops it. */
export async function startFirefoxInWsl(distribution: string, port: number): Promise<() => Promise<void>> {
  const server = spawn(
    "wsl.exe",
    ["-d", distribution, "--cd", path.join(__dirname, "wsl"), "--", "bash", "firefox-server.sh", String(port)],
    { stdio: ["ignore", "ignore", "inherit"] }
  );
  const stop = async () => {
    server.kill();
    spawnSync("wsl.exe", ["-d", distribution, "--", "pkill", "-f", `run-server --port ${port}`]);
  };
  const until = Date.now() + START_WAIT_MS;
  while (!(await listening(port))) {
    if (server.exitCode !== null || Date.now() > until) {
      await stop();
      throw new Error(
        `Playwright's server for Firefox did not start in WSL 2 (${distribution}). Run e2e/wsl/setup.sh there once.`
      );
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  return stop;
}
