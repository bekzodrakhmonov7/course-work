import { describe, expect, it } from "vitest";
import type { ChatStreamEvent, ModelChoice } from "./types";
import {
  createFakeApi,
  fakeHub,
  fakeHubModels,
  fakeMembership,
  fakePage,
  fakeUser,
  HUB_WITHOUT_EMBEDDING_MODEL,
} from "./fake";

const LOCAL_ANSWERING: ModelChoice = { provider: "local", name: "local-answering" };
const LOCAL_EMBEDDING: ModelChoice = { provider: "local", name: "bge-m3" };
const CLOUD_ANSWERING: ModelChoice = { provider: "cloud", name: "cloud-answering" };
const CLOUD_EMBEDDING: ModelChoice = { provider: "cloud", name: "cloud-embedding" };
const WITHOUT_EMBEDDING_MODEL = { status: 403, message: HUB_WITHOUT_EMBEDDING_MODEL };

/** The hub "Docs" with one page, its hub administrator signed in, an editor and a system administrator. */
function hubWithAPage() {
  const hubAdministrator = fakeUser({ email: "lead@example.com" });
  const editor = fakeUser({ email: "editor@example.com" });
  const systemAdministrator = fakeUser({ email: "root@example.com", role: "admin" });
  const hub = fakeHub({ name: "Docs" });
  const api = createFakeApi({
    users: [hubAdministrator, editor, systemAdministrator],
    hubs: [hub],
    pages: [fakePage({ hub_id: hub.id })],
    members: [fakeMembership(hub.id, hubAdministrator.id, "admin"), fakeMembership(hub.id, editor.id, "editor")],
    currentUser: hubAdministrator,
  });
  const as = (user: typeof editor) => ((api.state.currentUser = user), api);
  return { api, as, hub, hubAdministrator, editor, systemAdministrator };
}

const named = (models: { provider: string; name: string }[]) => models.map((m) => `${m.provider}/${m.name}`);

async function eventsOf(stream: AsyncIterable<ChatStreamEvent>): Promise<ChatStreamEvent[]> {
  const events: ChatStreamEvent[] = [];
  for await (const event of stream) events.push(event);
  return events;
}

describe("the fake API keeps a hub's model policy and models, as the server does", () => {
  it("starts a hub local only with the on-premises defaults, offered only on-premises answering models, to hub administrators only", async () => {
    const { api, as, hub, editor } = hubWithAPage();

    const models = await api.hubs.models(hub.id);

    expect(models).toMatchObject({
      policy: "local_only",
      answering_model: { ...LOCAL_ANSWERING, installation_default: true },
      default_answering_model: LOCAL_ANSWERING,
      embedding_model: LOCAL_EMBEDDING,
    });
    expect(named(models.models)).toEqual(["local/local-answering"]);
    await expect(as(editor).hubs.models(hub.id)).rejects.toMatchObject({ status: 403, message: "Insufficient hub role" });
  });

  it("keeps the default chosen by name by name, returns to following the default on its entry, and leaves it as it is when left out", async () => {
    const { api, hub } = hubWithAPage();

    const byName = await api.hubs.changeModels(hub.id, { answering_model: LOCAL_ANSWERING });
    const leftOut = await api.hubs.changeModels(hub.id, {});
    const following = await api.hubs.changeModels(hub.id, { answering_model: "installation_default" });

    expect(byName.answering_model).toEqual({ ...LOCAL_ANSWERING, installation_default: false });
    expect(leftOut.answering_model).toEqual({ ...LOCAL_ANSWERING, installation_default: false });
    expect(following.answering_model).toEqual({ ...LOCAL_ANSWERING, installation_default: true });
  });

  it("never offers nor takes a model of a switched-off provider, and changes nothing on a refusal", async () => {
    const { api, as, hub, hubAdministrator, systemAdministrator } = hubWithAPage();
    api.state.providers = [
      { name: "cloud", location: "cloud", models: [], switched_on: true, hubs: { answering: 0, embedding: 0 } },
    ];
    api.state.hubModels[hub.id] = fakeHubModels({ policy: "any_configured_provider" });
    await as(systemAdministrator).providers.switchOff("cloud");
    as(hubAdministrator);

    const anyProvider = await api.hubs.models(hub.id);
    await expect(
      api.hubs.changeModels(hub.id, { answering_model: CLOUD_ANSWERING })
    ).rejects.toMatchObject({
      status: 400,
      message: '"cloud-answering" of provider "cloud" is not permitted: its provider is switched off',
    });

    expect(named(anyProvider.models)).toEqual(["local/local-answering"]);
    expect((await api.hubs.models(hub.id)).answering_model).toEqual({ ...LOCAL_ANSWERING, installation_default: true });
  });

  it("refuses a cloud model under local only", async () => {
    const { api, hub } = hubWithAPage();

    await expect(api.hubs.changeModels(hub.id, { answering_model: CLOUD_ANSWERING })).rejects.toMatchObject({
      status: 400,
      message: '"cloud-answering" of provider "cloud" is not permitted by the hub\'s model policy',
    });
  });

  it("takes no question in a hub whose embedding model's provider is switched off, until it is switched on", async () => {
    const { api, as, hub, editor, systemAdministrator } = hubWithAPage();
    api.state.providers = [
      { name: "cloud", location: "cloud", models: [], switched_on: true, hubs: { answering: 0, embedding: 1 } },
    ];
    api.state.hubModels[hub.id] = fakeHubModels({ policy: "any_configured_provider", embedding_model: CLOUD_EMBEDDING });
    const session = await as(editor).chat.createSession({ hub_id: hub.id });

    await as(systemAdministrator).providers.switchOff("cloud");
    as(editor);

    expect((await api.hubs.get(hub.id)).without_embedding_model).toBe(true);
    await expect(api.chat.createSession({ hub_id: hub.id })).rejects.toMatchObject(WITHOUT_EMBEDDING_MODEL);
    await expect(eventsOf(api.chat.sendMessage(session.id, { content: "?" }))).rejects.toMatchObject(
      WITHOUT_EMBEDDING_MODEL
    );
    // Its chat sessions are still read, renamed and deleted.
    expect((await api.chat.getSession(session.id)).id).toBe(session.id);
    expect((await api.chat.renameSession(session.id, "Kept")).title).toBe("Kept");
    await api.chat.deleteSession(session.id);
    expect(await api.chat.listSessions(hub.id)).toEqual([]);

    await as(systemAdministrator).providers.switchOn("cloud");
    as(editor);
    expect((await api.hubs.get(hub.id)).without_embedding_model).toBe(false);
    expect((await api.chat.createSession({ hub_id: hub.id })).hub_id).toBe(hub.id);
  });

  it("takes no question in a hub whose embedding model is no longer registered", async () => {
    const { api, hub } = hubWithAPage();
    api.state.registeredModels = api.state.registeredModels.filter((m) => m.name !== LOCAL_EMBEDDING.name);

    expect((await api.hubs.get(hub.id)).without_embedding_model).toBe(true);
    await expect(api.chat.createSession({ hub_id: hub.id })).rejects.toMatchObject(WITHOUT_EMBEDDING_MODEL);
  });

  it("stops an answer that is arriving when the hub loses its embedding model", async () => {
    const { api, hub } = hubWithAPage();
    api.state.chatReplies = [{ type: "sentence", content: "First", quote_numbers: [1], quotes: [] }, { type: "sentence", content: " second", quote_numbers: [1], quotes: [] }, { type: "done" }];
    const session = await api.chat.createSession({ hub_id: hub.id });

    const events: ChatStreamEvent[] = [];
    for await (const event of api.chat.sendMessage(session.id, { content: "?" })) {
      events.push(event);
      if (events.length === 1) api.state.registeredModels = [];
    }

    expect(events).toEqual([
      { type: "sentence", content: "First", quote_numbers: [1], quotes: [] },
      { type: "error", content: HUB_WITHOUT_EMBEDDING_MODEL },
    ]);
  });

  it("gives a hub the installation's default answering model when its provider is switched off, and keeps its embedding model", async () => {
    const { api, as, hub, systemAdministrator } = hubWithAPage();
    api.state.providers = [
      { name: "cloud", location: "cloud", models: [], switched_on: true, hubs: { answering: 1, embedding: 1 } },
    ];
    api.state.hubModels[hub.id] = fakeHubModels({
      policy: "any_configured_provider",
      answering_model: CLOUD_ANSWERING,
      embedding_model: CLOUD_EMBEDDING,
    });
    api.makeCurrent();

    await as(systemAdministrator).providers.switchOff("cloud");

    expect(api.state.hubModels[hub.id]).toEqual({
      policy: "any_configured_provider",
      answering_model: "installation_default",
      embedding_model: CLOUD_EMBEDDING,
    });
    expect((await api.hubs.get(hub.id)).without_embedding_model).toBe(true);
  });

  it("refuses a change in an archived hub", async () => {
    const { api, as, hub, hubAdministrator, systemAdministrator } = hubWithAPage();

    await as(systemAdministrator).hubs.archive(hub.id);
    as(hubAdministrator);
    expect((await api.hubs.models(hub.id)).policy).toBe("local_only");
    await expect(api.hubs.changeModels(hub.id, { answering_model: LOCAL_ANSWERING })).rejects.toMatchObject({
      status: 403,
      message: "Hub is read-only",
    });
  });

  it("sets a hub's policy and embedding model when a system administrator creates it, and refuses a change of either", async () => {
    const { api, as, hubAdministrator, systemAdministrator } = hubWithAPage();
    as(systemAdministrator);

    const local = await api.hubs.create({ name: "Local", hub_administrator_id: hubAdministrator.id });
    const cloud = await api.hubs.create({
      name: "Cloud",
      hub_administrator_id: hubAdministrator.id,
      policy: "any_configured_provider",
      embedding_model: CLOUD_EMBEDDING,
    });
    await expect(
      api.hubs.create({ name: "No", hub_administrator_id: hubAdministrator.id, embedding_model: CLOUD_EMBEDDING })
    ).rejects.toMatchObject({
      status: 400,
      message: '"cloud-embedding" of provider "cloud" is not permitted by the hub\'s model policy',
    });
    await expect(
      api.hubs.create({
        name: "No",
        hub_administrator_id: hubAdministrator.id,
        policy: "any_configured_provider",
        embedding_model: CLOUD_ANSWERING,
      })
    ).rejects.toMatchObject({ status: 400, message: '"cloud-answering" of provider "cloud" is not a registered embedding model' });

    const directory = Object.fromEntries((await api.hubs.directory()).map((h) => [h.name, h]));
    expect(directory.Local).toMatchObject({ id: local.id, policy: "local_only", embedding_model: LOCAL_EMBEDDING });
    expect(directory.Cloud).toMatchObject({ id: cloud.id, policy: "any_configured_provider", embedding_model: CLOUD_EMBEDDING });
    expect(directory.No).toBeUndefined();
    as(hubAdministrator);
    for (const change of [{ policy: "local_only" }, { embedding_model: LOCAL_EMBEDDING }]) {
      await expect(api.hubs.changeModels(cloud.id, change as never)).rejects.toMatchObject({ status: 422 });
    }
    expect(await api.hubs.models(cloud.id)).toMatchObject({
      policy: "any_configured_provider",
      embedding_model: CLOUD_EMBEDDING,
    });
  });
});
