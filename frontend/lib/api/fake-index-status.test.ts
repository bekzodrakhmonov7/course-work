import { describe, expect, it } from "vitest";
import { ApiError } from "./errors";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

/** The hub "Docs" with the current page "Sencha", its editor Ann and its viewer Vic; Ann is signed in. */
function hubWithAViewer() {
  const ann = fakeUser({ email: "ann@example.com" });
  const vic = fakeUser({ email: "vic@example.com" });
  const hub = fakeHub({ name: "Docs" });
  const api = createFakeApi({
    users: [ann, vic],
    hubs: [hub],
    pages: [fakePage({ id: "sencha", hub_id: hub.id, title: "Sencha", created_by_id: ann.id })],
    members: [fakeMembership(hub.id, ann.id, "editor"), fakeMembership(hub.id, vic.id, "viewer")],
    currentUser: ann,
  });
  /** What `act` gives with Vic signed in. */
  async function asVic<T>(act: () => Promise<T>): Promise<T> {
    api.state.currentUser = vic;
    try {
      return await act();
    } finally {
      api.state.currentUser = ann;
    }
  }
  return { api, hubId: hub.id, asVic };
}

const pdf = (text: string) => new File([`%PDF-1.4\n${text}`], "report.pdf", { type: "application/pdf" });
const png = () => new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0])], "chart.png");

describe("the fake API serves editors the index status of every version, as the server does", () => {
  it("a saved version is queued until the worker's step, the newest becomes done and one it overtook skipped", async () => {
    const { api, hubId, asVic } = hubWithAViewer();
    await api.pages.update(hubId, "sencha", { content: "<p>gyokuro</p>" });
    await api.pages.update(hubId, "sencha", { content: "<p>matcha</p>" });

    expect((await api.pages.get(hubId, "sencha")).index_status?.state).toBe("queued");
    expect((await api.pages.versions(hubId, "sencha")).map((v) => v.index_status?.state)).toEqual(["queued", "queued"]);
    api.makeCurrent();
    expect((await api.pages.get(hubId, "sencha")).index_status?.state).toBe("done");
    const states = (await api.pages.versions(hubId, "sencha")).map((v) => [v.version_number, v.index_status?.state]);
    expect(states).toEqual([
      [2, "skipped"],
      [3, "done"],
    ]);

    expect((await asVic(() => api.pages.get(hubId, "sencha"))).index_status ?? null).toBeNull();
    expect((await asVic(() => api.pages.versions(hubId, "sencha"))).map((v) => v.index_status ?? null)).toEqual([null]);
  });

  it("an uploaded file of a searchable type is current only after the worker's step; an image at once", async () => {
    const { api, hubId, asVic } = hubWithAViewer();
    const report = await api.attachments.upload(hubId, "sencha", pdf("oolong"));
    const chart = await api.attachments.upload(hubId, "sencha", png());

    expect([report.current_version_number, report.index_status?.state]).toEqual([null, "queued"]);
    expect([chart.current_version_number, chart.index_status?.state]).toEqual([1, "not_searchable"]);
    expect((await asVic(() => api.attachments.list(hubId, "sencha"))).map((a) => [a.filename, a.index_status ?? null])).toEqual([
      ["chart.png", null],
    ]);

    api.makeCurrent();
    await api.attachments.upload(hubId, "sencha", pdf("sencha"));
    const listed = await api.attachments.list(hubId, "sencha");
    expect(listed.map((a) => [a.filename, a.current_version_number, a.index_status?.state]).sort()).toEqual([
      ["chart.png", 1, "not_searchable"],
      ["report.pdf", 1, "queued"],
    ]);
    expect((await api.attachments.versions(hubId, "sencha", report.id)).map((v) => [v.is_current, v.index_status?.state])).toEqual([
      [false, "queued"],
      [true, "done"],
    ]);
    expect((await asVic(() => api.attachments.versions(hubId, "sencha", report.id))).map((v) => v.index_status ?? null)).toEqual([null]);
  });

  it("tries a failed version again while it is the newest, for editors only", async () => {
    const { api, hubId, asVic } = hubWithAViewer();
    await api.pages.update(hubId, "sencha", { content: "<p>gyokuro</p>" });
    const failed = api.state.versions.find((v) => v.version_number === 2)!;
    // The worker could not read it.
    failed.index_status = { ...failed.index_status!, state: "failed", reason: "The text could not be read." };
    api.makeCurrent();
    expect((await api.pages.get(hubId, "sencha")).current_version_number).toBe(1);

    await expect(asVic(() => api.pages.tryAgain(hubId, "sencha", failed.id))).rejects.toMatchObject({ status: 403 });
    expect((await api.pages.tryAgain(hubId, "sencha", failed.id)).state).toBe("queued");
    api.makeCurrent();
    expect((await api.pages.get(hubId, "sencha")).current_version_number).toBe(2);

    await api.pages.update(hubId, "sencha", { content: "<p>matcha</p>" });
    const refused = await api.pages.tryAgain(hubId, "sencha", failed.id).catch((e: ApiError) => e);
    expect([refused instanceof ApiError && refused.status, (refused as ApiError).message]).toEqual([
      409,
      "Only a version whose indexing failed can be tried again.",
    ]);
  });

  it("tries a failed attachment version again while it is the newest", async () => {
    const { api, hubId } = hubWithAViewer();
    const report = await api.attachments.upload(hubId, "sencha", pdf("oolong"));
    const [failed] = api.state.attachmentVersions[report.id];
    // The worker could not read it.
    failed.index_status = { ...failed.index_status!, state: "failed", reason: "The file could not be read." };
    await api.attachments.upload(hubId, "sencha", pdf("sencha"));

    await expect(api.attachments.tryAgain(hubId, "sencha", report.id, 1)).rejects.toMatchObject({
      status: 409,
      message: "A newer version has been saved since. Only the newest version can be tried again.",
    });
  });
});
