import { describe, expect, it } from "vitest";
import type { ChatStreamEvent } from "./types";
import { createFakeApi, fakeHub, fakeMembership, fakeUser } from "./fake";

const HUB_IS_ARCHIVED = { status: 403, message: "Hub is archived" };

/** A hub with a member who is signed in, and a system administrator outside it who archives and brings back. */
function hubWithAMember() {
  const member = fakeUser({ email: "member@example.com" });
  const systemAdministrator = fakeUser({ email: "root@example.com", role: "admin" });
  const hub = fakeHub({ name: "Docs" });
  const api = createFakeApi({
    users: [member, systemAdministrator],
    hubs: [hub],
    members: [fakeMembership(hub.id, member.id)],
    currentUser: member,
  });
  const by = async (act: "archive" | "bringBack") => {
    api.state.currentUser = systemAdministrator;
    await api.hubs[act](hub.id);
    api.state.currentUser = member;
  };
  return { api, hub, archive: () => by("archive"), bringBack: () => by("bringBack") };
}

async function eventsOf(stream: AsyncIterable<ChatStreamEvent>): Promise<ChatStreamEvent[]> {
  const events: ChatStreamEvent[] = [];
  for await (const event of stream) events.push(event);
  return events;
}

describe("createFakeApi answers no question from an archived hub, as the server does", () => {
  it("refuses a new chat session in an archived hub", async () => {
    const { api, hub, archive } = hubWithAMember();
    await archive();

    await expect(api.chat.createSession({ hub_id: hub.id })).rejects.toMatchObject(HUB_IS_ARCHIVED);
    expect(await api.chat.listSessions(hub.id)).toEqual([]);
  });

  it("refuses a question in a chat session of an archived hub and does not keep it", async () => {
    const { api, hub, archive } = hubWithAMember();
    const session = await api.chat.createSession({ hub_id: hub.id });
    await archive();

    await expect(eventsOf(api.chat.sendMessage(session.id, { content: "What is a hub?" }))).rejects.toMatchObject(
      HUB_IS_ARCHIVED
    );
    expect((await api.chat.getSession(session.id)).messages).toEqual([]);
  });

  it("answers someone who is not a member of an archived hub as in any hub, before saying it is archived", async () => {
    const { api, hub, archive } = hubWithAMember();
    const session = await api.chat.createSession({ hub_id: hub.id });
    await archive();
    api.state.currentUser = fakeUser({ email: "outsider@example.com" });

    await expect(api.chat.createSession({ hub_id: hub.id })).rejects.toMatchObject({
      status: 403,
      message: "Hub access required",
    });
    await expect(eventsOf(api.chat.sendMessage(session.id, { content: "What is a hub?" }))).rejects.toMatchObject({
      status: 404,
    });
    expect(api.state.messages).toEqual([]);
  });

  it("still lists, shows and deletes the chat sessions of an archived hub", async () => {
    const { api, hub, archive } = hubWithAMember();
    const kept = await api.chat.createSession({ hub_id: hub.id, title: "Kept" });
    const dropped = await api.chat.createSession({ hub_id: hub.id, title: "Dropped" });
    await eventsOf(api.chat.sendMessage(kept.id, { content: "What is a hub?" }));
    await archive();

    expect((await api.chat.listSessions(hub.id)).map((s) => s.title)).toEqual(["Kept", "Dropped"]);
    expect((await api.chat.getSession(kept.id)).messages.map((m) => m.content)).toEqual(["What is a hub?"]);
    await api.chat.deleteSession(dropped.id);
    expect((await api.chat.listSessions(hub.id)).map((s) => s.title)).toEqual(["Kept"]);
  });

  it("ends an answer that is arriving when the hub is archived", async () => {
    const { api, hub, archive } = hubWithAMember();
    api.state.chatReplies = [
      { type: "token", content: "First" },
      { type: "token", content: " second" },
      { type: "done" },
    ];
    const session = await api.chat.createSession({ hub_id: hub.id });

    const events: ChatStreamEvent[] = [];
    for await (const event of api.chat.sendMessage(session.id, { content: "What is a hub?" })) {
      events.push(event);
      if (events.length === 1) await archive();
    }

    expect(events).toEqual([
      { type: "token", content: "First" },
      { type: "error", content: "You no longer have access to this hub" },
    ]);
  });

  it("takes questions in an old chat session again once the hub is brought back", async () => {
    const { api, hub, archive, bringBack } = hubWithAMember();
    const session = await api.chat.createSession({ hub_id: hub.id });
    await archive();
    await bringBack();

    expect(await eventsOf(api.chat.sendMessage(session.id, { content: "What is a hub?" }))).toEqual([
      { type: "token", content: "Hello" },
      { type: "sources", sources: [] },
      { type: "done", grounded: false, model: { provider: "local", name: "local-answering", location: "on_premises" } },
    ]);
    await expect(api.chat.createSession({ hub_id: hub.id })).resolves.toMatchObject({ hub_id: hub.id });
  });
});
