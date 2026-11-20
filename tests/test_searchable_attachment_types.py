"""An attachment that is not searchable says so (FR-07).

Whether an attachment type is searchable follows from the type alone and is
not stored: every attachment listed for a page carries it, and the search
index takes no passages from a type that is not searchable. Tested over HTTP
as a signed-in member; the search index's side is in tests/test_search_index.py.
"""

import pytest
from httpx import AsyncClient

from tests.test_attachment_types import ACCEPTED, RTF, _upload_place
from tests.test_attachment_versions import _hub_with_an_attachment
from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    auth_header,
    client,
    fake_storage,
)

# FR-07: documents, spreadsheets, presentations and text are searchable; legacy Word, RTF and images are not.
SEARCHABLE = {"pdf", "docx", "xlsx", "pptx", "csv", "md", "txt", "json", "yaml", "yml"}
NOT_SEARCHABLE = {"doc", "rtf", "png", "jpg", "jpeg", "gif", "webp"}


def test_every_accepted_extension_is_said_to_be_searchable_or_not():
    assert SEARCHABLE | NOT_SEARCHABLE == set(ACCEPTED)


# jpeg and yml are jpg and yaml under another name: the same attachment type.
@pytest.mark.parametrize("extension", [e for e in ACCEPTED if e not in ("jpeg", "yml")])
async def test_each_listed_attachment_says_whether_its_attachment_type_is_searchable(
    client: AsyncClient, extension: str
):
    upload, listed = await _upload_place(client)
    data, _ = ACCEPTED[extension]

    uploaded = await upload(f"tea.{extension}", data)

    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["is_searchable"] is (extension in SEARCHABLE)
    assert [a["is_searchable"] for a in await listed()] == [extension in SEARCHABLE]


async def test_an_uploaded_rtf_is_downloadable_and_not_searchable(client: AsyncClient):
    ctx = await _hub_with_an_attachment(client, file=("letter.rtf", RTF, "application/rtf"))
    headers = auth_header(ctx["viewer_token"])

    downloaded = await client.get(f"{ctx['attachment_url']}/download", headers=headers)
    [entry] = (await client.get(ctx["attachments_url"], headers=headers)).json()

    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.content == RTF
    assert downloaded.headers["content-disposition"].startswith("attachment")
    assert (entry["filename"], entry["is_searchable"]) == ("letter.rtf", False)
