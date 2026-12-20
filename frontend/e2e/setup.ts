import { request, type APIRequestContext, type APIResponse } from "@playwright/test";
import { startFirefoxInContainer } from "./firefox-in-container";
import { FIREFOX_SERVER_PORT, baseUrl, credentials, edgeInContainer, firefoxInContainer, TEST_PAGE } from "./settings";

/** How long the page may take to be indexed: the embedding model may run on the processor. */
const INDEXING_WAIT_MS = 15 * 60 * 1000;

async function send(what: string, answer: () => Promise<APIResponse>): Promise<APIResponse> {
  for (;;) {
    const response = await answer();
    // The API's limits per address are waited out, as the evaluation's harness does.
    if (response.status() === 429) {
      await new Promise((r) => setTimeout(r, Number(response.headers()["retry-after"] ?? "60") * 1000));
      continue;
    }
    if (!response.ok()) throw new Error(`${what}: ${response.status()} ${await response.text()}`);
    return response;
  }
}

async function waitUntilIndexed(api: APIRequestContext, hubId: string, pageId: string): Promise<void> {
  const until = Date.now() + INDEXING_WAIT_MS;
  for (;;) {
    const page = await (await send("Reading the test page", () => api.get(`hubs/${hubId}/pages/${pageId}`))).json();
    const status = page.index_status;
    if (status?.state === "done") return;
    if (["held", "rejected", "failed"].includes(status?.state)) {
      throw new Error(`The test page was not indexed: its index status is ${status.state} (${status.reason ?? ""})`);
    }
    if (Date.now() > until) throw new Error(`The test page was not indexed in ${INDEXING_WAIT_MS / 60000} minutes`);
    await new Promise((r) => setTimeout(r, 2000));
  }
}

/**
 * Before the flows: the system administrator of the installation makes a hub of its own for the run, with one page,
 * and waits until the page is indexed, so that a question can be answered from it. Through the API, as the web client
 * does; the flows themselves are the browsers'. Never on the installation loaded with the evaluation's fixture.
 */
async function makeHubAndPage(): Promise<void> {
  const base = baseUrl();
  const { email, password } = credentials();
  const api = await request.newContext({
    baseURL: `${base}/api/`,
    ignoreHTTPSErrors: true,
    // The API takes a request that changes data only from the wiki's own pages.
    extraHTTPHeaders: { Origin: base },
  });
  try {
    await send("Signing in", () => api.post("auth/token", { form: { username: email, password } }));
    const me = await (await send("Reading the signed-in user", () => api.get("auth/me"))).json();
    const name = `Browser tests ${new Date().toISOString().replace(/[:.]/g, "-")}`;
    const hub = await (
      await send("Creating the hub", () =>
        api.post("hubs", {
          data: { name, description: "Made by the browser tests.", hub_administrator_id: me.id },
        })
      )
    ).json();
    await send("Setting the hub's answering model", () =>
      api.patch(`hubs/${hub.id}/models`, { data: { answering_model: "installation_default" } })
    );
    const page = await (
      await send("Creating the page", () =>
        api.post(`hubs/${hub.id}/pages`, { data: { title: TEST_PAGE.title, content: TEST_PAGE.content } })
      )
    ).json();
    await waitUntilIndexed(api, hub.id, page.id);
    await send("Signing out", () => api.post("auth/sign-out"));
    // Read by the tests, which run after this in processes of their own.
    process.env.WIKI_E2E_HUB_ID = hub.id;
    process.env.WIKI_E2E_HUB_NAME = name;
    process.env.WIKI_E2E_PAGE_ID = page.id;
  } finally {
    await api.dispose();
  }
}

/** The run's hub and page, and Firefox's container when Firefox runs there; returns what stops the container. */
export default async function globalSetup(): Promise<(() => Promise<void>) | undefined> {
  const stop =
    firefoxInContainer() || edgeInContainer()
      ? await startFirefoxInContainer(FIREFOX_SERVER_PORT, edgeInContainer())
      : undefined;
  try {
    await makeHubAndPage();
  } catch (e) {
    await stop?.();
    throw e;
  }
  return stop;
}