import { spawnSync } from "node:child_process";
import { connect } from "node:net";

/**
 * Firefox for the browser tests where Playwright's Windows build of Firefox would not open the demonstration:
 * Playwright's Linux build in Microsoft's Playwright image on Docker, on the same computer, behind Playwright's browser
 * server, which the tests reach as ws://127.0.0.1:<port>/. The image's tag is the version of @playwright/test, so the
 * server and the tests are of one version. The browser reaches the wiki through the tests' own network
 * (connectOptions.exposeNetwork), so the wiki's address is the same for all three browsers.
 *
 * With `edge`, the stable Linux build of Microsoft Edge is installed into the same container first
 * (`playwright install msedge`, from Microsoft's package repository), for a computer with no Edge: the same server
 * then starts Firefox or Edge, whichever a project asks for.
 */

const NAME = "wiki-e2e-firefox";

/** How long the server may take to start: npx fetches Playwright into the container first. */
const START_WAIT_MS = 180_000;

/** The same with Edge to install first: its package and what it needs are fetched. */
const START_WAIT_WITH_EDGE_MS = 1_800_000;

/** What the container runs: Playwright's browser server, after the installation of Edge when it is asked for. */
export function containerCommand(version: string, port: number, edge: boolean): string[] {
  const server = ["npx", "-y", `playwright@${version}`, "run-server", "--port", String(port), "--host", "0.0.0.0"];
  if (!edge) return server;
  return ["sh", "-c", `npx -y playwright@${version} install msedge && exec ${server.join(" ")}`];
}

export function playwrightVersion(): string {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  return require("@playwright/test/package.json").version;
}

export function firefoxImage(): string {
  return `mcr.microsoft.com/playwright:v${playwrightVersion()}-noble`;
}

function docker(args: string[]): { status: number | null; output: string } {
  const r = spawnSync("docker", args, { encoding: "utf8" });
  return { status: r.status, output: `${r.stdout ?? ""}${r.stderr ?? ""}`.trim() };
}

/** Whether the server answers on the port: a WebSocket upgrade it accepts. */
function serving(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = connect(port, "127.0.0.1");
    socket.once("connect", () => {
      socket.write(
        "GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
          "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n"
      );
    });
    socket.once("data", (data) => (socket.destroy(), resolve(data.toString().startsWith("HTTP/1.1 101"))));
    socket.once("error", () => resolve(false));
    socket.once("close", () => resolve(false));
  });
}

/** Starts the container; resolves with what stops and removes it. */
export async function startFirefoxInContainer(port: number, edge = false): Promise<() => Promise<void>> {
  docker(["rm", "-f", NAME]);
  const version = playwrightVersion();
  const started = docker([
    "run", "--detach", "--rm", "--init", "--ipc=host", "--name", NAME,
    "--publish", `127.0.0.1:${port}:${port}`,
    firefoxImage(),
    ...containerCommand(version, port, edge),
  ]);
  if (started.status !== 0) throw new Error(`The Firefox container did not start: ${started.output}`);
  const stop = async () => void docker(["rm", "-f", NAME]);
  const until = Date.now() + (edge ? START_WAIT_WITH_EDGE_MS : START_WAIT_MS);
  while (!(await serving(port))) {
    const running = docker(["inspect", "--format", "{{.State.Running}}", NAME]).output === "true";
    if (!running || Date.now() > until) {
      const logs = docker(["logs", NAME]).output;
      await stop();
      throw new Error(`Playwright's browser server did not start in its container (${firefoxImage()}): ${logs}`);
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  return stop;
}
