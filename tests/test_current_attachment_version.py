"""An attachment version becomes current when its indexing is done, as a page version does (docs/adr/0005).

Files are uploaded and read over HTTP by an editor and a viewer; the worker is
the wiki's second process, which the test steps itself (`client.worker.step()`).
The extractor and the embedding model are fakes the test makes fail. What a
question is answered from is what the search index finds in the hub.
"""

import uuid
from urllib.parse import unquote

from course_work.models import WorkState
from course_work.services.search_index import NO_TEXT_IN_FILE, UNREADABLE_FILE
from tests.api import WikiClient, auth_header, login, run_the_worker, time_passes, wiki_client
from tests.fakes import FakeExtractor, FakeStorageService, UnreliableEmbedding
from tests.test_auth_hubs_pages import _setup_hub_with_members

FIRST = b"%PDF-1.4\n|oolong"
SECOND = b"%PDF-1.4\n|sencha"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
# A legacy Word document: an OLE compound file.
DOC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504 + b"\xec\xa5\xc1\x00" + b"\x00" * 60


class Hub:
    """A hub with an editor and a viewer, and a page of the editor's to attach files to."""

    def __init__(self, client: WikiClient, ctx: dict, page_id: str):
        self.client, self.id, self.page_id = client, ctx["hub_id"], page_id
        self.editor, self.viewer = auth_header(ctx["editor_token"]), auth_header(ctx["viewer_token"])
        self.attachments_url = f"/hubs/{self.id}/pages/{page_id}/attachments"

    async def upload(self, name: str, data: bytes) -> dict:
        uploaded = await self.client.post(self.attachments_url, headers=self.editor, files={"file": (name, data)})
        assert uploaded.status_code == 201, uploaded.text
        return uploaded.json()

    async def answered_from(self) -> list[str]:
        """The passages of attachments a question in the hub can be answered from, the PDF header left out."""
        found = await self.client.search_index.search("anything", [uuid.UUID(self.id)], limit=50)
        return sorted(p.text for p in found if p.source_type == "attachment" and not p.text.startswith("%PDF"))

    async def listed(self, headers: dict) -> list[str]:
        """The names of the attachments of the page, as its list and the page itself give them."""
        listed = await self.client.get(self.attachments_url, headers=headers)
        page = await self.client.get(f"/hubs/{self.id}/pages/{self.page_id}", headers=headers)
        assert (listed.status_code, page.status_code) == (200, 200), (listed.text, page.text)
        names = [a["filename"] for a in listed.json()]
        if headers is self.viewer:
            assert sorted(a["filename"] for a in page.json()["attachments"]) == sorted(names)
        return names

    async def download(self, attachment_id: str, headers: dict, number: int | None = None):
        version = f"/versions/{number}" if number else ""
        return await self.client.get(f"{self.attachments_url}/{attachment_id}{version}/download", headers=headers)

    async def versions(self, attachment_id: str, headers: dict) -> list[tuple[int, bool]]:
        listed = await self.client.get(f"{self.attachments_url}/{attachment_id}/versions", headers=headers)
        assert listed.status_code == 200, listed.text
        return [(v["version_number"], v["is_current"]) for v in listed.json()]


async def _hub(client: WikiClient) -> Hub:
    ctx = await _setup_hub_with_members(client)
    page = await client.post(
        f"/hubs/{ctx['hub_id']}/pages", headers=auth_header(ctx["editor_token"]), json={"title": "Tea", "content": ""}
    )
    assert page.status_code == 201, page.text
    await run_the_worker(client)
    return Hub(client, ctx, page.json()["id"])


async def _attempts(client: WikiClient) -> list[WorkState]:
    """Run the worker until nothing is due; what came of each piece of work it took."""
    attempts = []
    while (attempt := await client.worker.step()) is not None:
        attempts.append(attempt.state)
    return attempts


# ---------- answers and viewers follow the current version ----------


async def test_after_a_second_upload_questions_are_answered_from_the_first_file_until_the_worker_has_finished(client):
    hub = await _hub(client)
    await hub.upload("report.pdf", FIRST)
    await run_the_worker(client)

    await hub.upload("report.pdf", SECOND)

    assert await hub.answered_from() == ["oolong"]
    await run_the_worker(client)
    assert await hub.answered_from() == ["sencha"]


async def test_a_viewer_downloads_the_first_file_until_the_second_is_current_and_cannot_fetch_the_second_by_number(
    client,
):
    hub = await _hub(client)
    attachment = await hub.upload("report.pdf", FIRST)
    await run_the_worker(client)

    again = await hub.upload("report.pdf", SECOND)

    # The upload answers with the version it created; answers still come from the first.
    assert (again["version_count"], again["current_version_number"]) == (2, 1)
    assert (await hub.download(attachment["id"], hub.viewer)).content == FIRST
    assert await hub.versions(attachment["id"], hub.viewer) == [(1, True)]
    [entry] = (await client.get(hub.attachments_url, headers=hub.viewer)).json()
    assert (entry["version_count"], entry["current_version_number"], entry["file_size"]) == (1, 1, len(FIRST))
    refused = await hub.download(attachment["id"], hub.viewer, number=2)
    assert (refused.status_code, refused.json()["detail"]) == (404, "Attachment version not found")
    # Editors list and fetch every version; the attachment's own route is the current version for everyone.
    assert await hub.versions(attachment["id"], hub.editor) == [(2, False), (1, True)]
    assert (await hub.download(attachment["id"], hub.editor, number=2)).content == SECOND
    assert (await hub.download(attachment["id"], hub.editor)).content == FIRST

    await run_the_worker(client)

    assert (await hub.download(attachment["id"], hub.viewer)).content == SECOND
    assert await hub.versions(attachment["id"], hub.viewer) == [(2, True), (1, False)]
    assert (await hub.download(attachment["id"], hub.viewer, number=2)).content == SECOND


async def test_a_first_upload_of_a_searchable_type_is_an_unavailable_attachment_to_a_viewer_until_it_is_current(
    client,
):
    hub = await _hub(client)

    attachment = await hub.upload("report.pdf", FIRST)

    assert attachment["current_version_number"] is None
    assert await hub.listed(hub.viewer) == []
    for refused in (
        await hub.download(attachment["id"], hub.viewer),
        await hub.download(attachment["id"], hub.viewer, number=1),
        await client.get(f"{hub.attachments_url}/{attachment['id']}/versions", headers=hub.viewer),
    ):
        assert (refused.status_code, refused.json()["detail"]) == (404, "Attachment not found")
    assert await hub.answered_from() == []
    # The editor sees it, its versions, and fetches its bytes.
    assert await hub.listed(hub.editor) == ["report.pdf"]
    assert await hub.versions(attachment["id"], hub.editor) == [(1, False)]
    assert (await hub.download(attachment["id"], hub.editor)).content == FIRST

    await run_the_worker(client)

    assert await hub.listed(hub.viewer) == ["report.pdf"]
    assert (await hub.download(attachment["id"], hub.viewer)).content == FIRST
    assert await hub.answered_from() == ["oolong"]


# ---------- two uploads before the worker runs ----------


async def test_two_uploads_before_the_worker_runs_the_second_becomes_current_and_the_first_is_skipped(client):
    hub = await _hub(client)
    attachment = await hub.upload("report.pdf", FIRST)
    await hub.upload("report.pdf", SECOND)

    assert sorted(await _attempts(client)) == [WorkState.done, WorkState.skipped]

    assert await hub.answered_from() == ["sencha"]
    # The skipped version never became current, so a viewer does not see it.
    assert await hub.versions(attachment["id"], hub.viewer) == [(2, True)]
    assert await hub.versions(attachment["id"], hub.editor) == [(2, True), (1, False)]


# ---------- archived hubs ----------


async def test_an_upload_waiting_when_its_hub_is_archived_becomes_current_once_the_hub_is_brought_back(client):
    hub = await _hub(client)
    attachment = await hub.upload("report.pdf", FIRST)
    await run_the_worker(client)
    await hub.upload("report.pdf", SECOND)
    await hub.upload("notes.txt", b"assam")
    admin = await login(client, "admin@example.com")
    assert (await client.post(f"/admin/hubs/{hub.id}/archive", headers=auth_header(admin))).status_code == 200

    await run_the_worker(client)
    # An archived hub answers nothing (FR-10).
    assert await hub.answered_from() == []
    assert (await hub.download(attachment["id"], hub.viewer)).content == FIRST

    assert (await client.post(f"/admin/hubs/{hub.id}/bring-back", headers=auth_header(admin))).status_code == 200
    await run_the_worker(client)
    assert await hub.answered_from() == ["assam", "sencha"]
    assert (await hub.download(attachment["id"], hub.viewer)).content == SECOND


# ---------- failures ----------


async def test_an_unreadable_pdf_fails_at_once_and_the_earlier_version_still_answers_and_is_what_viewers_download(
    sessions,
):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await _hub(client)
        attachment = await hub.upload("report.pdf", FIRST)
        await run_the_worker(client)
        extractor.fail = True

        await hub.upload("report.pdf", SECOND)
        attempt = await client.worker.step()

        assert (attempt.state, attempt.failure) == (WorkState.failed, UNREADABLE_FILE)
        await time_passes(client, days=1)
        assert await _attempts(client) == []
        assert await hub.answered_from() == ["oolong"]
        assert (await hub.download(attachment["id"], hub.viewer)).content == FIRST
        assert await hub.versions(attachment["id"], hub.viewer) == [(1, True)]


async def test_a_file_of_a_searchable_type_that_holds_no_text_fails_at_once_and_the_earlier_version_stays_current(
    client,
):
    hub = await _hub(client)
    attachment = await hub.upload("notes.txt", b"oolong")
    await run_the_worker(client)

    # The fake extractor finds no passage in it.
    await hub.upload("notes.txt", b"|")
    attempt = await client.worker.step()

    assert (attempt.state, attempt.failure) == (WorkState.failed, NO_TEXT_IN_FILE)
    assert await _attempts(client) == []
    assert await hub.answered_from() == ["oolong"]
    assert (await hub.download(attachment["id"], hub.viewer)).content == b"oolong"
    assert await hub.versions(attachment["id"], hub.viewer) == [(1, True)]


async def test_a_page_version_with_no_text_still_becomes_current_with_no_passages(client):
    hub = await _hub(client)
    saved = await client.patch(f"/hubs/{hub.id}/pages/{hub.page_id}", headers=hub.editor, json={"content": "oolong"})
    assert saved.status_code == 200, saved.text
    await run_the_worker(client)

    saved = await client.patch(f"/hubs/{hub.id}/pages/{hub.page_id}", headers=hub.editor, json={"content": ""})
    assert saved.status_code == 200, saved.text

    assert await _attempts(client) == [WorkState.done]
    read = (await client.get(f"/hubs/{hub.id}/pages/{hub.page_id}", headers=hub.viewer)).json()
    assert (read["content"], read["latest_version_number"]) == ("", 3)
    found = await client.search_index.search("anything", [uuid.UUID(hub.id)], limit=50)
    assert [p.text for p in found if p.source_type == "page"] == []


# ---------- types that give no passages ----------


async def test_an_image_and_a_legacy_word_document_are_current_as_soon_as_stored_with_no_work(client):
    hub = await _hub(client)

    for name, data in (("chart.png", PNG), ("letter.doc", DOC)):
        stored = await hub.upload(name, data)

        assert (stored["current_version_number"], stored["is_searchable"]) == (1, False)
        assert await client.worker.step() is None
        fetched = await hub.download(stored["id"], hub.viewer)
        assert (fetched.status_code, fetched.content) == (200, data)
        assert await hub.versions(stored["id"], hub.viewer) == [(1, True)]

        again = await hub.upload(name, data + b"\x01")
        assert again["current_version_number"] == 2
        assert await client.worker.step() is None
        assert (await hub.download(stored["id"], hub.viewer)).content == data + b"\x01"
    assert await hub.listed(hub.viewer) == ["letter.doc", "chart.png"]


async def test_an_image_reference_shows_a_viewer_the_new_image_at_once(client):
    hub = await _hub(client)
    image = await hub.upload("chart.png", PNG)

    await hub.upload("chart.png", PNG + b"\x01")

    shown = await hub.download(image["id"], hub.viewer)
    assert shown.headers["content-disposition"].startswith("inline;")
    assert unquote(shown.headers["content-disposition"].split("filename*=UTF-8''")[1]) == "chart.png"
    assert shown.content == PNG + b"\x01"


# ---------- the API process ----------


async def test_the_api_process_neither_downloads_nor_extracts_nor_embeds_for_an_upload(sessions):
    storage, extractor, embedding = FakeStorageService(), FakeExtractor(), UnreliableEmbedding(size=16)
    async with wiki_client(sessions, storage=storage, extractor=extractor, embedding=embedding) as client:
        hub = await _hub(client)
        before = (storage.downloads, extractor.files_read, embedding.embedded)

        await hub.upload("report.pdf", FIRST)
        await hub.upload("report.pdf", SECOND)

        assert (storage.downloads, extractor.files_read, embedding.embedded) == before
        # The worker does it, for the newest version: the first was overtaken.
        await run_the_worker(client)
        assert (storage.downloads, extractor.files_read, embedding.embedded) == (
            before[0] + 1, before[1] + 1, before[2] + 1
        )
