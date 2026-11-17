import pytest
from httpx import ASGITransport, AsyncClient

from course_work.deps import get_db, get_search_index, get_storage
from course_work.main import create_app
from tests.fakes import FakeStorageService, make_search_index


@pytest.fixture
async def fake_storage():
    return FakeStorageService()


@pytest.fixture
async def client(sessions, fake_storage):
    async def override_get_db():
        async with sessions() as session:
            yield session

    # A real search index over the test database, with fakes for Docling, the
    # embedding provider and storage, so background syncs stay inside the test.
    search_index = make_search_index(sessions, storage=fake_storage)
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_search_index] = lambda: search_index
    app.dependency_overrides[get_storage] = lambda: fake_storage
    # Reset the rate limiter between tests so limits don't accumulate
    if hasattr(app.state, "limiter") and hasattr(app.state.limiter, "reset"):
        app.state.limiter.reset()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client


async def register(client: AsyncClient, email: str, password: str = "long-secure-password") -> dict:
    response = await client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": email.split("@")[0]},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def login(client: AsyncClient, email: str, password: str = "long-secure-password") -> str:
    response = await client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def create_user(client: AsyncClient, token: str, email: str) -> dict:
    response = await client.post(
        "/users",
        headers=auth_header(token),
        json={"email": email, "password": "long-secure-password", "full_name": email.split("@")[0]},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_first_registered_user_is_admin_and_public_registration_closes(client: AsyncClient):
    admin = await register(client, "admin@example.com")
    assert admin["role"] == "admin"

    # Login and check default hub exists
    token = await login(client, "admin@example.com")
    hubs_response = await client.get("/hubs", headers=auth_header(token))
    assert hubs_response.status_code == 200
    hubs = hubs_response.json()
    assert len(hubs) == 1
    hub_id = hubs[0]["id"]

    # Check default page exists
    pages_response = await client.get(f"/hubs/{hub_id}/pages", headers=auth_header(token))
    assert pages_response.status_code == 200
    pages = pages_response.json()
    assert len(pages) == 1
    assert "Lorem ipsum" in pages[0]["content"]

    response = await client.post(
        "/auth/register",
        json={"email": "second@example.com", "password": "long-secure-password"},
    )
    assert response.status_code == 403


async def test_hub_membership_controls_page_access_and_versions(client: AsyncClient):
    await register(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    editor = await create_user(client, admin_token, "editor@example.com")
    viewer = await create_user(client, admin_token, "viewer@example.com")
    outsider = await create_user(client, admin_token, "outsider@example.com")

    hub_response = await client.post(
        "/hubs",
        headers=auth_header(admin_token),
        json={"name": "Knowledge Base"},
    )
    assert hub_response.status_code == 201, hub_response.text
    hub_id = hub_response.json()["id"]

    editor_assign_response = await client.post(
        f"/hubs/{hub_id}/members",
        headers=auth_header(admin_token),
        json={"user_id": editor["id"], "role": "editor"},
    )
    assert editor_assign_response.status_code == 200, editor_assign_response.text
    viewer_assign_response = await client.post(
        f"/hubs/{hub_id}/members",
        headers=auth_header(admin_token),
        json={"user_id": viewer["id"], "role": "viewer"},
    )
    assert viewer_assign_response.status_code == 200, viewer_assign_response.text

    editor_token = await login(client, "editor@example.com")
    viewer_token = await login(client, "viewer@example.com")
    outsider_token = await login(client, "outsider@example.com")

    page_response = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(editor_token),
        json={"title": "Launch Plan", "content": "Version 1"},
    )
    assert page_response.status_code == 201, page_response.text
    page_id = page_response.json()["id"]
    assert page_response.json()["created_by"]["email"] == "editor@example.com"
    assert page_response.json()["created_by"]["full_name"] == "editor"

    # Read page should also include the author
    read_response = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(viewer_token)
    )
    assert read_response.json()["created_by"]["email"] == "editor@example.com"

    outsider_pages_response = await client.get(
        f"/hubs/{hub_id}/pages", headers=auth_header(outsider_token)
    )
    assert outsider_pages_response.status_code == 403

    viewer_page_response = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(viewer_token)
    )
    assert viewer_page_response.status_code == 200, viewer_page_response.text

    viewer_update_response = await client.patch(
        f"/hubs/{hub_id}/pages/{page_id}",
        headers=auth_header(viewer_token),
        json={"content": "Viewer edit"},
    )
    assert viewer_update_response.status_code == 403

    editor_update_response = await client.patch(
        f"/hubs/{hub_id}/pages/{page_id}",
        headers=auth_header(editor_token),
        json={"content": "Version 2"},
    )
    assert editor_update_response.status_code == 200, editor_update_response.text

    versions_response = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}/versions", headers=auth_header(viewer_token)
    )
    assert versions_response.status_code == 200, versions_response.text
    versions = versions_response.json()
    assert [version["version_number"] for version in versions] == [2, 1]



async def test_document_pages_hierarchy(client: AsyncClient):
    # 1. Register & login
    await register(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    
    # 2. Create a hub
    hub_response = await client.post(
        "/hubs",
        headers=auth_header(admin_token),
        json={"name": "Wiki Hub"},
    )
    assert hub_response.status_code == 201
    hub_id = hub_response.json()["id"]
    
    # 3. Create a parent page
    parent_response = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(admin_token),
        json={
            "title": "Engineering Wiki",
            "content": "Root page",
        }
    )
    assert parent_response.status_code == 201, parent_response.text
    parent_data = parent_response.json()
    parent_id = parent_data["id"]
    assert parent_data["parent_id"] is None

    # 4. Create a child page under the parent page
    child_response = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(admin_token),
        json={
            "title": "Coding Standards",
            "content": "Python standards",
            "parent_id": parent_id,
        }
    )
    assert child_response.status_code == 201, child_response.text
    child_data = child_response.json()
    child_id = child_data["id"]
    assert child_data["parent_id"] == parent_id

    # 5. Verify invalid parent_id returns 404
    import uuid
    bad_parent_response = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(admin_token),
        json={
            "title": "Standard Rules",
            "content": "Some standards",
            "parent_id": str(uuid.uuid4())
        }
    )
    assert bad_parent_response.status_code == 404
    
    # 6. Test updating parent_id to own page returns 400
    self_parent_response = await client.patch(
        f"/hubs/{hub_id}/pages/{child_id}",
        headers=auth_header(admin_token),
        json={"parent_id": child_id}
    )
    assert self_parent_response.status_code == 400
    
    # 7. Test updating parent_id to a descendant causing circular dependency returns 400
    circular_parent_response = await client.patch(
        f"/hubs/{hub_id}/pages/{parent_id}",
        headers=auth_header(admin_token),
        json={"parent_id": child_id}
    )
    assert circular_parent_response.status_code == 400
    assert circular_parent_response.json()["detail"] == "Cannot set a descendant page as parent"

    # 8. A save that does not mention parent_id leaves the page where it is
    rename_response = await client.patch(
        f"/hubs/{hub_id}/pages/{child_id}",
        headers=auth_header(admin_token),
        json={"title": "Coding Standards 2"},
    )
    assert rename_response.status_code == 200
    assert rename_response.json()["parent_id"] == parent_id

    # 9. An explicit null parent_id moves the page to the top of the hub, without a new version
    to_top_response = await client.patch(
        f"/hubs/{hub_id}/pages/{child_id}",
        headers=auth_header(admin_token),
        json={"parent_id": None},
    )
    assert to_top_response.status_code == 200
    assert to_top_response.json()["parent_id"] is None
    assert to_top_response.json()["latest_version_number"] == 2


async def test_starter_page_has_a_latest_version_that_cannot_be_restored(client: AsyncClient):
    await register(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    hub_id = (await client.get("/hubs", headers=auth_header(token))).json()[0]["id"]
    page = (await client.get(f"/hubs/{hub_id}/pages", headers=auth_header(token))).json()[0]
    assert page["latest_version_number"] == 1

    versions = (
        await client.get(f"/hubs/{hub_id}/pages/{page['id']}/versions", headers=auth_header(token))
    ).json()
    assert [(v["version_number"], v["is_latest"]) for v in versions] == [(1, True)]

    restore = await client.post(
        f"/hubs/{hub_id}/pages/{page['id']}/versions/{versions[0]['id']}/restore",
        headers=auth_header(token),
    )
    assert restore.status_code == 400
    assert restore.json()["detail"] == "Already the latest version"



async def test_attachments_feature(client: AsyncClient):
    # 1. Setup users and hub
    await register(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    
    editor = await create_user(client, admin_token, "editor@example.com")
    viewer = await create_user(client, admin_token, "viewer@example.com")
    
    editor_token = await login(client, "editor@example.com")
    viewer_token = await login(client, "viewer@example.com")
    
    hub_response = await client.post(
        "/hubs",
        headers=auth_header(admin_token),
        json={"name": "Science Hub"},
    )
    assert hub_response.status_code == 201
    hub_id = hub_response.json()["id"]
    
    # Assign memberships
    await client.post(
        f"/hubs/{hub_id}/members",
        headers=auth_header(admin_token),
        json={"user_id": editor["id"], "role": "editor"},
    )
    await client.post(
        f"/hubs/{hub_id}/members",
        headers=auth_header(admin_token),
        json={"user_id": viewer["id"], "role": "viewer"},
    )
    
    # Create page
    page_resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(editor_token),
        json={"title": "Chemistry Notes", "content": "Organic chemistry"},
    )
    assert page_resp.status_code == 201
    page_id = page_resp.json()["id"]
    
    # 2. Upload file: editor succeeds
    files = {"file": ("notes.pdf", b"%PDF-1.4\n%test pdf content here", "application/pdf")}
    upload_resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(editor_token),
        files=files,
    )
    assert upload_resp.status_code == 201, upload_resp.text
    attachment = upload_resp.json()
    assert attachment["filename"] == "notes.pdf"
    assert attachment["content_type"] == "application/pdf"
    assert attachment["file_size"] == len(b"%PDF-1.4\n%test pdf content here")
    attachment_id = attachment["id"]
    
    # 3. Upload file: viewer fails (403 Forbidden)
    upload_viewer_resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(viewer_token),
        files=files,
    )
    assert upload_viewer_resp.status_code == 403
    
    # 4. List attachments: viewer succeeds
    list_resp = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(viewer_token),
    )
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1
    assert list_resp.json()[0]["filename"] == "notes.pdf"
    
    # 5. Signed link: made for images only, so the viewer is refused one for a PDF
    signed_resp = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/signed-url",
        headers=auth_header(viewer_token),
    )
    assert signed_resp.status_code == 400

    # 6. Download proxy: viewer succeeds
    download_resp = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/download",
        headers=auth_header(viewer_token),
    )
    assert download_resp.status_code == 200
    assert download_resp.content == b"%PDF-1.4\n%test pdf content here"
    assert download_resp.headers["content-type"] == "application/pdf"
    cd = download_resp.headers["content-disposition"]
    # RFC 6266: filename* (percent-encoded) + ASCII fallback filename
    assert "filename*=UTF-8''notes.pdf" in cd
    assert "fallback_notes.pdf" in cd

    # 7. Delete attachment: viewer fails
    del_viewer = await client.delete(
        f"/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}",
        headers=auth_header(viewer_token),
    )
    assert del_viewer.status_code == 403

    # 8. Delete attachment: editor succeeds
    del_editor = await client.delete(
        f"/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}",
        headers=auth_header(editor_token),
    )
    assert del_editor.status_code == 204
    
    # Verify listed attachments is now empty
    list_after = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(editor_token),
    )
    assert list_after.status_code == 200
    assert len(list_after.json()) == 0


async def _setup_hub_with_page(client: AsyncClient) -> tuple[str, str, str]:
    """Helper: create a system administrator, a hub, and a page. Returns (hub_id, page_id, token)."""
    await register(client, "owner@example.com")
    token = await login(client, "owner@example.com")
    hub_resp = await client.post(
        "/hubs", headers=auth_header(token), json={"name": "Upload Hub"}
    )
    assert hub_resp.status_code == 201, hub_resp.text
    hub_id = hub_resp.json()["id"]
    page_resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": "Upload Page", "content": "initial"},
    )
    assert page_resp.status_code == 201, page_resp.text
    page_id = page_resp.json()["id"]
    return hub_id, page_id, token


async def test_refused_attachment_operations_answer_with_a_status_and_a_reason(
    client: AsyncClient, fake_storage: FakeStorageService
):
    """Each refusal of `Attachments` reaches the client as its own status with a `detail`.

    The rules themselves are tested in tests/test_attachments.py.
    """
    hub_id, page_id, token = await _setup_hub_with_page(client)
    headers = auth_header(token)
    attachments_url = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

    async def upload(filename: str, data: bytes, content_type: str, to: str = attachments_url):
        return await client.post(to, headers=headers, files={"file": (filename, data, content_type)})

    def refused(response, status_code: int, reason: str) -> None:
        assert response.status_code == status_code, response.text
        assert reason in response.json()["detail"]

    uploaded = await upload("pic.png", png, "image/png")
    assert uploaded.status_code == 201, uploaded.text
    attachment_url = f"{attachments_url}/{uploaded.json()['id']}"
    nowhere = "00000000-0000-0000-0000-000000000000"

    # 415: not an accepted attachment type, or not the type it claims to be
    refused(await upload("evil.exe", b"MZ" + b"\x00" * 100, "application/x-msdownload"), 415, "Unsupported file type")
    refused(await upload("pic.png", b"%PDF-1.4\n", "image/png"), 415, "does not match declared type")
    # 413: over the size limit of its attachment type (10 MB for an image)
    refused(await upload("big.png", png + b"\x00" * (10 * 1024 * 1024), "image/png"), 413, "File too large")
    # 400: a signed link outside one minute to one hour
    refused(
        await client.get(f"{attachment_url}/signed-url?expires_in=59", headers=headers),
        400,
        "expires_in must be between 60 and 3600 seconds",
    )
    # 404: no such attachment on the page, or no such page in the hub
    refused(await client.get(f"{attachments_url}/{nowhere}/download", headers=headers), 404, "Attachment not found")
    refused(await client.delete(f"{attachments_url}/{nowhere}", headers=headers), 404, "Attachment not found")
    refused(
        await upload("pic.png", png, "image/png", to=f"/hubs/{hub_id}/pages/{nowhere}/attachments"),
        404,
        "Page not found",
    )
    # 400: a signed link to an attachment that is not an image
    notes = await upload("notes.txt", b"plain text", "text/plain")
    assert notes.status_code == 201, notes.text
    refused(
        await client.get(f"{attachments_url}/{notes.json()['id']}/signed-url", headers=headers),
        400,
        "A signed link is made for images only",
    )
    # 403: a signed link that the wiki did not sign
    signed = (await client.get(f"{attachment_url}/signed-url", headers=headers)).json()["url"]
    refused(await client.get(signed[:-1] + ("0" if signed[-1] != "0" else "1")), 403, "expired or is not valid")
    # 502: storage did not do its part
    fake_storage.fail_uploads = fake_storage.fail_downloads = True
    refused(await upload("pic.png", png, "image/png"), 502, "Failed to store file in storage")
    refused(await client.get(f"{attachment_url}/download", headers=headers), 502, "Failed to retrieve file from storage")
    refused(await client.get(signed), 502, "Failed to retrieve file from storage")

    # Nothing but the two uploads that succeeded was added.
    listed = await client.get(attachments_url, headers=headers)
    assert {a["id"] for a in listed.json()} == {uploaded.json()["id"], notes.json()["id"]}


async def test_an_upload_declaring_more_than_any_attachment_may_weigh_is_refused(client: AsyncClient):
    """The largest attachment is 50 MB; a request that says it carries 52 MB is not looked into."""
    hub_id, page_id, token = await _setup_hub_with_page(client)
    attachments_url = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    declared = {"Content-Length": str(52 * 1024 * 1024)}

    refused = await client.post(
        attachments_url,
        headers=auth_header(token) | declared,
        files={"file": ("pic.png", png, "image/png")},
    )
    assert refused.status_code == 413, refused.text
    assert "too large" in refused.json()["detail"]

    # The body is refused before anything is done with it, the sign-in check included.
    unsigned = await client.post(
        attachments_url, headers=declared, files={"file": ("pic.png", png, "image/png")}
    )
    assert unsigned.status_code == 413, unsigned.text

    listed = await client.get(attachments_url, headers=auth_header(token))
    assert listed.json() == []


async def test_an_upload_is_accepted_up_to_the_limit_of_its_attachment_type_and_no_further(
    client: AsyncClient,
):
    """10 MB for an image, 50 MB for a document: at the limit is accepted, one byte over is not."""
    hub_id, page_id, token = await _setup_hub_with_page(client)
    attachments_url = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    mb = 1024 * 1024
    png = b"\x89PNG\r\n\x1a\n"

    async def upload(filename: str, data: bytes, content_type: str, **headers: str):
        return await client.post(
            attachments_url,
            headers=auth_header(token) | headers,
            files={"file": (filename, data, content_type)},
        )

    def too_large(response, megabytes: int) -> None:
        assert response.status_code == 413, response.text
        detail = response.json()["detail"]
        assert "File too large" in detail
        assert f"Maximum size for this file type is {megabytes} MB." in detail

    image = await upload("full.png", png + b"\x00" * (10 * mb - len(png)), "image/png")
    assert image.status_code == 201, image.text
    assert image.json()["file_size"] == 10 * mb
    too_large(await upload("over.png", png + b"\x00" * (10 * mb - len(png) + 1), "image/png"), 10)

    text = await upload("full.txt", b"a" * (50 * mb), "text/plain")
    assert text.status_code == 201, text.text
    assert text.json()["file_size"] == 50 * mb
    too_large(await upload("over.txt", b"a" * (50 * mb + 1), "text/plain"), 50)
    # A request that understates its length gets no further than an honest one.
    too_large(
        await upload("far-over.txt", b"a" * (51 * mb), "text/plain", **{"Content-Length": "1024"}),
        50,
    )

    listed = await client.get(attachments_url, headers=auth_header(token))
    assert {a["id"] for a in listed.json()} == {image.json()["id"], text.json()["id"]}


async def test_a_signed_link_fetches_an_image_with_no_session(client: AsyncClient):
    hub_id, page_id, token = await _setup_hub_with_page(client)
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    uploaded = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files={"file": ("pic.png", png, "image/png")},
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment_url = f"/hubs/{hub_id}/pages/{page_id}/attachments/{uploaded.json()['id']}"

    # Asking for the link takes a session...
    assert (await client.get(f"{attachment_url}/signed-url")).status_code == 401
    signed = await client.get(f"{attachment_url}/signed-url?expires_in=60", headers=auth_header(token))
    assert signed.status_code == 200, signed.text
    assert signed.json()["expires_in"] == 60
    link = signed.json()["url"]
    # ...and the link is a path from the API root, for the client to put its base URL before.
    assert link.startswith(f"/attachments/{uploaded.json()['id']}/signed?")

    # Following it takes none: an <img> sends no token.
    fetched = await client.get(link)

    assert fetched.status_code == 200, fetched.text
    assert fetched.content == png
    assert fetched.headers["content-type"] == "image/png"
    # The bytes are served from the wiki's own origin, so the browser must not guess at their type.
    assert fetched.headers["x-content-type-options"] == "nosniff"

    # Once the attachment is deleted, the link fetches nothing.
    assert (await client.delete(attachment_url, headers=auth_header(token))).status_code == 204
    assert (await client.get(link)).status_code == 404


async def _upload_and_download(client: AsyncClient, filename: str) -> tuple[str, str, str]:
    """Upload a text attachment under `filename` and download it.

    Returns (the name the wiki kept, the plain `filename` of the
    Content-Disposition header, the decoded `filename*` of the same header).
    """
    from urllib.parse import unquote

    hub_id, page_id, token = await _setup_hub_with_page(client)
    attachments_url = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    # The form is written by hand: httpx would send a double quote as %22, and
    # the wiki would keep those three characters instead of the quote.
    escaped = filename.replace("\\", "\\\\").replace('"', '\\"')
    form = (
        "--boundary\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{escaped}"\r\n'
        "Content-Type: text/plain\r\n"
        "\r\n"
        "plain text\r\n"
        "--boundary--\r\n"
    ).encode()
    uploaded = await client.post(
        attachments_url,
        headers={**auth_header(token), "Content-Type": "multipart/form-data; boundary=boundary"},
        content=form,
    )
    assert uploaded.status_code == 201, uploaded.text

    downloaded = await client.get(
        f"{attachments_url}/{uploaded.json()['id']}/download", headers=auth_header(token)
    )

    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.content == b"plain text"
    disposition = downloaded.headers["content-disposition"]
    prefix, separator, encoded = disposition.partition("\"; filename*=UTF-8''")
    assert separator and prefix.startswith('attachment; filename="'), disposition
    return uploaded.json()["filename"], prefix.removeprefix('attachment; filename="'), unquote(encoded)


async def test_an_attachment_with_a_cyrillic_filename_downloads_under_that_name(client: AsyncClient):
    kept, plain, encoded = await _upload_and_download(client, "отчёт.txt")

    assert kept == "отчёт.txt"
    # filename* carries the real name; the plain filename is for old clients and is ASCII only.
    assert encoded == "отчёт.txt"
    assert plain == "fallback______.txt"


async def test_an_attachment_with_a_quote_and_a_backslash_in_its_filename_downloads(client: AsyncClient):
    kept, plain, encoded = await _upload_and_download(client, 'back\\slash "quoted".txt')

    # On Windows the wiki keeps only what follows the backslash, as the last part of a path.
    assert kept in ('back\\slash "quoted".txt', 'slash "quoted".txt')
    assert encoded == kept
    assert plain in ("fallback_back_slash _quoted_.txt", "fallback_slash _quoted_.txt")


async def test_an_ascii_filename_is_sent_in_both_forms_unchanged(client: AsyncClient):
    kept, plain, encoded = await _upload_and_download(client, "notes v2 (final).txt")

    assert kept == encoded == "notes v2 (final).txt"
    assert plain == "fallback_notes v2 (final).txt"


async def test_attachment_public_includes_is_image(client: AsyncClient):
    hub_id, page_id, token = await _setup_hub_with_page(client)

    image_files = {"file": ("pic.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16, "image/png")}
    img_resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files=image_files,
    )
    assert img_resp.status_code == 201, img_resp.text
    assert img_resp.json()["is_image"] is True

    doc_files = {"file": ("doc.pdf", b"%PDF-1.4\n%test document", "application/pdf")}
    doc_resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files=doc_files,
    )
    assert doc_resp.status_code == 201, doc_resp.text
    assert doc_resp.json()["is_image"] is False


async def test_page_public_includes_attachments(client: AsyncClient):
    hub_id, page_id, token = await _setup_hub_with_page(client)
    files = {"file": ("notes.pdf", b"%PDF-1.4\n%more pdf content", "application/pdf")}
    upload = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files=files,
    )
    assert upload.status_code == 201, upload.text
    attachment_id = upload.json()["id"]

    page_resp = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token)
    )
    assert page_resp.status_code == 200
    page = page_resp.json()
    assert "attachments" in page
    assert len(page["attachments"]) == 1
    assert page["attachments"][0]["id"] == attachment_id
    assert page["attachments"][0]["is_image"] is False
    # VULN-007: storage_path should NOT be exposed in the API response
    assert "storage_path" not in page["attachments"][0]


async def _setup_hub_with_editor(client: AsyncClient) -> dict:
    """Shared helper: admin + hub + editor member. Returns ids/tokens."""
    await register(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    editor = await create_user(client, admin_token, "editor@example.com")

    hub_resp = await client.post(
        "/hubs", headers=auth_header(admin_token), json={"name": "Versioning Hub"}
    )
    assert hub_resp.status_code == 201, hub_resp.text
    hub_id = hub_resp.json()["id"]

    assign = await client.post(
        f"/hubs/{hub_id}/members",
        headers=auth_header(admin_token),
        json={"user_id": editor["id"], "role": "editor"},
    )
    assert assign.status_code == 200, assign.text

    return {
        "hub_id": hub_id,
        "admin_token": admin_token,
        "editor_token": await login(client, "editor@example.com"),
    }


async def test_page_versions_endpoint_includes_is_latest_for_every_row(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Flag", "content": "a"},
    )
    page_id = page_resp.json()["id"]
    await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"content": "b"},
    )

    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    items = versions.json()
    # Every row carries the is_latest field; exactly one is true.
    assert all("is_latest" in v for v in items)
    assert sum(1 for v in items if v["is_latest"]) == 1


async def _setup_hub_with_members(client: AsyncClient) -> dict:
    """Shared helper: admin + hub + editor + viewer + outsider. Returns ids/tokens."""
    await register(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    editor = await create_user(client, admin_token, "editor@example.com")
    viewer = await create_user(client, admin_token, "viewer@example.com")
    outsider = await create_user(client, admin_token, "outsider@example.com")

    hub_resp = await client.post(
        "/hubs", headers=auth_header(admin_token), json={"name": "Member Hub"}
    )
    assert hub_resp.status_code == 201, hub_resp.text
    hub_id = hub_resp.json()["id"]

    for user, role in [(editor, "editor"), (viewer, "viewer")]:
        assign = await client.post(
            f"/hubs/{hub_id}/members",
            headers=auth_header(admin_token),
            json={"user_id": user["id"], "role": role},
        )
        assert assign.status_code == 200, assign.text

    return {
        "hub_id": hub_id,
        "admin_token": admin_token,
        "editor_token": await login(client, "editor@example.com"),
        "viewer_token": await login(client, "viewer@example.com"),
        "outsider_token": await login(client, "outsider@example.com"),
    }


# ── Restore tests ──────────────────────────────────────────────────────────

async def test_restore_old_version_appends_new_latest(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Doc", "content": "original"},
    )
    assert page_resp.status_code == 201, page_resp.text
    page_id = page_resp.json()["id"]

    # Edit -> v2
    edit = await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Doc v2", "content": "new body"},
    )
    assert edit.json()["latest_version_number"] == 2

    # Fetch versions to get v1 id
    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    items = versions.json()
    v1 = next(v for v in items if v["version_number"] == 1)

    # Restore v1
    restore = await client.post(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions/{v1['id']}/restore",
        headers=auth_header(ctx["editor_token"]),
    )
    assert restore.status_code == 200, restore.text
    body = restore.json()
    assert body["latest_version_number"] == 3
    assert body["title"] == "Doc"
    assert body["content"] == "original"

    # Verify version rows
    versions_after = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    rows = versions_after.json()
    assert [r["version_number"] for r in rows] == [3, 2, 1]
    assert next(r for r in rows if r["version_number"] == 3)["is_latest"] is True
    assert next(r for r in rows if r["version_number"] == 2)["is_latest"] is False
    assert next(r for r in rows if r["version_number"] == 1)["is_latest"] is False
    assert next(r for r in rows if r["version_number"] == 2)["title"] == "Doc v2"
    assert next(r for r in rows if r["version_number"] == 2)["content"] == "new body"


async def test_restore_latest_version_returns_400(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Only", "content": "one"},
    )
    page_id = page_resp.json()["id"]
    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    v1 = versions.json()[0]

    resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions/{v1['id']}/restore",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 400


async def test_viewer_cannot_restore(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "X", "content": "y"},
    )
    page_id = page_resp.json()["id"]
    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    v1 = versions.json()[0]

    resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions/{v1['id']}/restore",
        headers=auth_header(ctx["viewer_token"]),
    )
    assert resp.status_code == 403


async def test_non_member_cannot_restore(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "X", "content": "y"},
    )
    page_id = page_resp.json()["id"]
    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    v1 = versions.json()[0]

    resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions/{v1['id']}/restore",
        headers=auth_header(ctx["outsider_token"]),
    )
    assert resp.status_code == 403


async def test_restore_nonexistent_version_404(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "X", "content": "y"},
    )
    page_id = page_resp.json()["id"]
    import uuid as _uuid

    resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions/{_uuid.uuid4()}/restore",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 404


# ── Page deletion tests ────────────────────────────────────────────────────


async def test_editor_can_delete_page(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "To Delete", "content": "goodbye"},
    )
    page_id = page_resp.json()["id"]

    resp = await client.delete(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 204

    # Page is gone
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 404


async def test_deleting_a_page_with_an_attachment_erases_its_bytes(
    client: AsyncClient, fake_storage: FakeStorageService
):
    ctx = await _setup_hub_with_editor(client)
    hub_id, headers = ctx["hub_id"], auth_header(ctx["editor_token"])
    page_id = (
        await client.post(f"/hubs/{hub_id}/pages", headers=headers, json={"title": "With an attachment"})
    ).json()["id"]
    upload = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=headers,
        files={"file": ("notes.txt", b"some notes", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    path = f"{hub_id}/{page_id}/{upload.json()['id']}"
    assert fake_storage.has(path)

    resp = await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=headers)

    assert resp.status_code == 204
    assert (await client.get(f"/hubs/{hub_id}/pages/{page_id}", headers=headers)).status_code == 404
    assert not fake_storage.has(path)


async def test_viewer_cannot_delete_page(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "X", "content": "y"},
    )
    page_id = page_resp.json()["id"]

    resp = await client.delete(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["viewer_token"]),
    )
    assert resp.status_code == 403


async def test_non_member_cannot_delete_page(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "X", "content": "y"},
    )
    page_id = page_resp.json()["id"]

    resp = await client.delete(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["outsider_token"]),
    )
    assert resp.status_code == 403


async def test_delete_page_404(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    import uuid as _uuid

    resp = await client.delete(
        f"/hubs/{ctx['hub_id']}/pages/{_uuid.uuid4()}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 404


# ── My role tests ──────────────────────────────────────────────────────────

async def test_my_role_admin(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    # The first registered user is a system administrator; create a hub administrator who is not.
    admin2 = await create_user(client, ctx["admin_token"], "admin2@example.com")
    await client.post(
        f"/hubs/{ctx['hub_id']}/members",
        headers=auth_header(ctx["admin_token"]),
        json={"user_id": admin2["id"], "role": "admin"},
    )
    token = await login(client, "admin2@example.com")
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/my-role",
        headers=auth_header(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "admin"
    assert resp.json()["global_role"] == "user"


async def test_my_role_editor(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/my-role",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "editor"
    assert resp.json()["global_role"] == "user"


async def test_my_role_viewer(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/my-role",
        headers=auth_header(ctx["viewer_token"]),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "viewer"
    assert resp.json()["global_role"] == "user"


async def test_my_role_system_administrator_who_is_a_member(client: AsyncClient):
    # The system administrator created the hub, which made them its hub administrator.
    ctx = await _setup_hub_with_members(client)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/my-role",
        headers=auth_header(ctx["admin_token"]),
    )
    assert resp.status_code == 200
    assert resp.json() == {"role": "admin", "global_role": "admin"}


async def test_my_role_non_member(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/my-role",
        headers=auth_header(ctx["outsider_token"]),
    )
    assert resp.status_code == 403


# ── User management: system administrators are peers ──────────────────────

async def _first_registrant(client: AsyncClient) -> tuple[dict, str]:
    """Register the first user, who administers the wiki. Returns the user and their token."""
    await register(client, "first@example.com")
    token = await login(client, "first@example.com")
    me = await client.get("/auth/me", headers=auth_header(token))
    assert me.status_code == 200, me.text
    return me.json(), token


async def _system_administrator(client: AsyncClient, token: str, email: str) -> tuple[dict, str]:
    """Create a user, give them the global role `admin`, sign them in. Returns the user and their token."""
    user = await create_user(client, token, email)
    resp = await client.patch(f"/users/{user['id']}", headers=auth_header(token), json={"role": "admin"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "admin"
    return resp.json(), await login(client, email)


async def test_a_system_administrator_who_is_not_the_first_registrant_can_promote_a_user(client: AsyncClient):
    _, first_token = await _first_registrant(client)
    _, second_token = await _system_administrator(client, first_token, "second@example.com")
    user = await create_user(client, second_token, "regular@example.com")

    resp = await client.patch(
        f"/users/{user['id']}", headers=auth_header(second_token), json={"role": "admin"}
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "admin"
    # The promoted user has the same standing: they manage users too.
    promoted_token = await login(client, "regular@example.com")
    assert (await client.get("/users", headers=auth_header(promoted_token))).status_code == 200


async def test_a_system_administrator_can_create_a_system_administrator(client: AsyncClient):
    _, first_token = await _first_registrant(client)
    _, second_token = await _system_administrator(client, first_token, "second@example.com")

    resp = await client.post(
        "/users",
        headers=auth_header(second_token),
        json={"email": "third@example.com", "password": "long-secure-password", "role": "admin"},
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["role"] == "admin"


async def test_the_global_role_superadmin_is_rejected_as_invalid(client: AsyncClient):
    _, token = await _first_registrant(client)
    user = await create_user(client, token, "regular@example.com")

    created = await client.post(
        "/users",
        headers=auth_header(token),
        json={"email": "third@example.com", "password": "long-secure-password", "role": "superadmin"},
    )
    updated = await client.patch(f"/users/{user['id']}", headers=auth_header(token), json={"role": "superadmin"})

    assert created.status_code == 422, created.text
    assert updated.status_code == 422, updated.text


async def test_a_system_administrator_can_demote_another_the_first_registrant_included(client: AsyncClient):
    first, first_token = await _first_registrant(client)
    _, second_token = await _system_administrator(client, first_token, "second@example.com")
    third, _ = await _system_administrator(client, first_token, "third@example.com")

    for target in (third, first):
        resp = await client.patch(
            f"/users/{target['id']}", headers=auth_header(second_token), json={"role": "user"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["role"] == "user"
        assert resp.json()["is_active"] is True


async def test_a_system_administrator_can_deactivate_and_reactivate_another_the_first_registrant_included(
    client: AsyncClient,
):
    first, first_token = await _first_registrant(client)
    _, second_token = await _system_administrator(client, first_token, "second@example.com")
    third, third_token = await _system_administrator(client, first_token, "third@example.com")

    for target, target_token in ((third, third_token), (first, first_token)):
        resp = await client.patch(
            f"/users/{target['id']}", headers=auth_header(second_token), json={"is_active": False}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["is_active"] is False
        # Deactivation leaves the global role alone and is immediate.
        assert resp.json()["role"] == target["role"]
        assert (await client.get("/users", headers=auth_header(target_token))).status_code == 401

        resp = await client.patch(
            f"/users/{target['id']}", headers=auth_header(second_token), json={"is_active": True}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["is_active"] is True
        assert resp.json()["role"] == target["role"]
        assert (await client.get("/users", headers=auth_header(target_token))).status_code == 200


async def test_a_system_administrator_cannot_deactivate_themselves(client: AsyncClient):
    first, first_token = await _first_registrant(client)
    second, second_token = await _system_administrator(client, first_token, "second@example.com")

    for me, token in ((first, first_token), (second, second_token)):
        resp = await client.patch(f"/users/{me['id']}", headers=auth_header(token), json={"is_active": False})
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"] == "System administrators cannot deactivate themselves"
        # Keeping yourself active is not a change.
        resp = await client.patch(f"/users/{me['id']}", headers=auth_header(token), json={"is_active": True})
        assert resp.status_code == 200, resp.text


async def test_a_system_administrator_cannot_change_their_own_global_role(client: AsyncClient):
    first, first_token = await _first_registrant(client)
    second, second_token = await _system_administrator(client, first_token, "second@example.com")

    for me, token in ((first, first_token), (second, second_token)):
        resp = await client.patch(f"/users/{me['id']}", headers=auth_header(token), json={"role": "user"})
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"] == "System administrators cannot change their own global role"
        assert (await client.get("/auth/me", headers=auth_header(token))).json()["role"] == me["role"]


async def test_a_system_administrator_can_save_their_full_name_while_naming_their_current_global_role(
    client: AsyncClient,
):
    first, first_token = await _first_registrant(client)
    second, second_token = await _system_administrator(client, first_token, "second@example.com")

    for me, token in ((first, first_token), (second, second_token)):
        resp = await client.patch(
            f"/users/{me['id']}",
            headers=auth_header(token),
            json={"full_name": "Renamed", "role": me["role"], "is_active": True},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["full_name"] == "Renamed"
        assert resp.json()["role"] == me["role"]


async def test_a_demoted_system_administrator_is_refused_by_user_management_on_their_next_request(
    client: AsyncClient,
):
    _, first_token = await _first_registrant(client)
    second, second_token = await _system_administrator(client, first_token, "second@example.com")
    assert (await client.get("/users", headers=auth_header(second_token))).status_code == 200

    resp = await client.patch(f"/users/{second['id']}", headers=auth_header(first_token), json={"role": "user"})
    assert resp.status_code == 200, resp.text

    # Same token as before the demotion.
    assert (await client.get("/users", headers=auth_header(second_token))).status_code == 403
    resp = await client.post(
        "/users",
        headers=auth_header(second_token),
        json={"email": "new@example.com", "password": "long-secure-password"},
    )
    assert resp.status_code == 403


async def test_a_demoted_system_administrator_keeps_exactly_the_hubs_they_are_a_member_of(client: AsyncClient):
    _, first_token = await _first_registrant(client)
    second, second_token = await _system_administrator(client, first_token, "second@example.com")

    own = await client.post("/hubs", headers=auth_header(second_token), json={"name": "Second's hub"})
    assert own.status_code == 201, own.text
    own_hub_id = own.json()["id"]
    other = await client.post("/hubs", headers=auth_header(first_token), json={"name": "First's hub"})
    assert other.status_code == 201, other.text
    other_hub_id = other.json()["id"]
    joined = await client.post("/hubs", headers=auth_header(first_token), json={"name": "Joined hub"})
    assert joined.status_code == 201, joined.text
    joined_hub_id = joined.json()["id"]
    resp = await client.post(
        f"/hubs/{joined_hub_id}/members",
        headers=auth_header(first_token),
        json={"user_id": second["id"], "role": "viewer"},
    )
    assert resp.status_code == 200, resp.text

    async def members(hub_id: str, token: str = first_token) -> list[tuple[str, str]]:
        resp = await client.get(f"/hubs/{hub_id}/members", headers=auth_header(token))
        assert resp.status_code == 200, resp.text
        return sorted((m["user_id"], m["role"]) for m in resp.json())

    # Only a hub administrator lists the members, and in their own hub that is the second one.
    own_members_before = await members(own_hub_id, second_token)
    other_members_before = await members(other_hub_id)
    joined_members_before = await members(joined_hub_id)
    assert (second["id"], "admin") in own_members_before
    # The global role never opened a hub they are not a member of, so there is nothing to lose.
    assert (await client.get(f"/hubs/{other_hub_id}/pages", headers=auth_header(second_token))).status_code == 403

    resp = await client.patch(f"/users/{second['id']}", headers=auth_header(first_token), json={"role": "user"})
    assert resp.status_code == 200, resp.text

    assert (await client.get(f"/hubs/{own_hub_id}/pages", headers=auth_header(second_token))).status_code == 200
    my_role = await client.get(f"/hubs/{own_hub_id}/my-role", headers=auth_header(second_token))
    assert my_role.json() == {"role": "admin", "global_role": "user"}
    assert (await client.get(f"/hubs/{other_hub_id}/pages", headers=auth_header(second_token))).status_code == 403
    assert await members(own_hub_id, second_token) == own_members_before
    assert await members(other_hub_id) == other_members_before
    assert (await client.get(f"/hubs/{joined_hub_id}/pages", headers=auth_header(second_token))).status_code == 200
    my_role = await client.get(f"/hubs/{joined_hub_id}/my-role", headers=auth_header(second_token))
    assert my_role.json() == {"role": "viewer", "global_role": "user"}
    assert await members(joined_hub_id) == joined_members_before


# ── The global role gives nothing inside a hub (ADR 0008) ─────────────────

async def _hub_with_a_system_administrator_outside(client: AsyncClient) -> dict:
    """A hub with a two-version page and an attachment, made by the first registrant,
    and a second system administrator who is not a member of it."""
    _, member_token = await _first_registrant(client)
    outsider, outsider_token = await _system_administrator(client, member_token, "outside@example.com")

    hub = await client.post("/hubs", headers=auth_header(member_token), json={"name": "Members only"})
    assert hub.status_code == 201, hub.text
    hub_url = f"/hubs/{hub.json()['id']}"
    page = await client.post(
        f"{hub_url}/pages", headers=auth_header(member_token), json={"title": "Plan", "content": "first"}
    )
    assert page.status_code == 201, page.text
    page_url = f"{hub_url}/pages/{page.json()['id']}"
    edited = await client.patch(page_url, headers=auth_header(member_token), json={"content": "second"})
    assert edited.status_code == 200, edited.text
    versions = await client.get(f"{page_url}/versions", headers=auth_header(member_token))
    first_version = next(v for v in versions.json() if not v["is_latest"])
    uploaded = await client.post(
        f"{page_url}/attachments",
        headers=auth_header(member_token),
        files={"file": ("notes.pdf", b"%PDF-1.4\n%notes", "application/pdf")},
    )
    assert uploaded.status_code == 201, uploaded.text

    return {
        "hub_url": hub_url,
        "page_url": page_url,
        "attachment_url": f"{page_url}/attachments/{uploaded.json()['id']}",
        "restore_url": f"{page_url}/versions/{first_version['id']}/restore",
        "member_token": member_token,
        "outsider": outsider,
        "outsider_token": outsider_token,
    }


async def test_a_system_administrator_who_is_not_a_member_reads_nothing_of_a_hub(client: AsyncClient):
    ctx = await _hub_with_a_system_administrator_outside(client)
    headers = auth_header(ctx["outsider_token"])

    for url in (
        ctx["hub_url"],
        f"{ctx['hub_url']}/pages",
        ctx["page_url"],
        f"{ctx['page_url']}/versions",
        f"{ctx['page_url']}/attachments",
        f"{ctx['attachment_url']}/download",
        f"{ctx['attachment_url']}/signed-url",
    ):
        resp = await client.get(url, headers=headers)
        assert resp.status_code == 403, f"{url}: {resp.status_code} {resp.text}"


async def test_a_system_administrator_who_is_not_a_member_changes_nothing_in_a_hub(client: AsyncClient):
    ctx = await _hub_with_a_system_administrator_outside(client)
    headers = auth_header(ctx["outsider_token"])

    refusals = {
        "create a page": await client.post(
            f"{ctx['hub_url']}/pages", headers=headers, json={"title": "Mine", "content": "x"}
        ),
        "edit a page": await client.patch(ctx["page_url"], headers=headers, json={"content": "third"}),
        "restore a version": await client.post(ctx["restore_url"], headers=headers),
        "upload an attachment": await client.post(
            f"{ctx['page_url']}/attachments",
            headers=headers,
            files={"file": ("more.pdf", b"%PDF-1.4\n%more", "application/pdf")},
        ),
        "delete an attachment": await client.delete(ctx["attachment_url"], headers=headers),
        "delete a page": await client.delete(ctx["page_url"], headers=headers),
    }

    for action, resp in refusals.items():
        assert resp.status_code == 403, f"{action}: {resp.status_code} {resp.text}"
    # The hub is as its member left it.
    member = auth_header(ctx["member_token"])
    pages = (await client.get(f"{ctx['hub_url']}/pages", headers=member)).json()
    assert [(p["title"], p["content"]) for p in pages] == [("Plan", "second")]
    attachments = (await client.get(f"{ctx['page_url']}/attachments", headers=member)).json()
    assert [a["filename"] for a in attachments] == ["notes.pdf"]


async def test_a_system_administrator_who_is_not_a_member_neither_lists_nor_changes_the_members(
    client: AsyncClient,
):
    ctx = await _hub_with_a_system_administrator_outside(client)
    headers = auth_header(ctx["outsider_token"])
    members_url = f"{ctx['hub_url']}/members"
    members_before = (await client.get(members_url, headers=auth_header(ctx["member_token"]))).json()

    listed = await client.get(members_url, headers=headers)
    # Not even themselves: a system administrator cannot let themselves in.
    assigned = await client.post(
        members_url, headers=headers, json={"user_id": ctx["outsider"]["id"], "role": "admin"}
    )

    assert listed.status_code == 403, listed.text
    assert assigned.status_code == 403, assigned.text
    assert (await client.get(members_url, headers=auth_header(ctx["member_token"]))).json() == members_before


async def test_my_role_refuses_a_system_administrator_who_is_not_a_member(client: AsyncClient):
    ctx = await _hub_with_a_system_administrator_outside(client)

    resp = await client.get(f"{ctx['hub_url']}/my-role", headers=auth_header(ctx["outsider_token"]))

    assert resp.status_code == 403, resp.text


async def test_a_system_administrator_who_is_a_viewer_reads_the_hub_and_no_more(client: AsyncClient):
    ctx = await _hub_with_a_system_administrator_outside(client)
    members_url = f"{ctx['hub_url']}/members"
    resp = await client.post(
        members_url,
        headers=auth_header(ctx["member_token"]),
        json={"user_id": ctx["outsider"]["id"], "role": "viewer"},
    )
    assert resp.status_code == 200, resp.text
    headers = auth_header(ctx["outsider_token"])

    my_role = await client.get(f"{ctx['hub_url']}/my-role", headers=headers)
    assert my_role.json() == {"role": "viewer", "global_role": "admin"}
    for url in (ctx["hub_url"], f"{ctx['hub_url']}/pages", ctx["page_url"], f"{ctx['page_url']}/versions"):
        resp = await client.get(url, headers=headers)
        assert resp.status_code == 200, f"{url}: {resp.status_code} {resp.text}"

    refusals = {
        "create a page": await client.post(
            f"{ctx['hub_url']}/pages", headers=headers, json={"title": "Mine", "content": "x"}
        ),
        "edit a page": await client.patch(ctx["page_url"], headers=headers, json={"content": "third"}),
        "restore a version": await client.post(ctx["restore_url"], headers=headers),
        "delete an attachment": await client.delete(ctx["attachment_url"], headers=headers),
        "delete a page": await client.delete(ctx["page_url"], headers=headers),
        "list the members": await client.get(members_url, headers=headers),
        "make themselves hub administrator": await client.post(
            members_url, headers=headers, json={"user_id": ctx["outsider"]["id"], "role": "admin"}
        ),
    }
    for action, resp in refusals.items():
        assert resp.status_code == 403, f"{action}: {resp.status_code} {resp.text}"


async def test_the_list_of_hubs_holds_only_the_hubs_a_system_administrator_is_a_member_of(client: AsyncClient):
    ctx = await _hub_with_a_system_administrator_outside(client)
    headers = auth_header(ctx["outsider_token"])

    async def hub_names(token_headers: dict[str, str]) -> list[str]:
        resp = await client.get("/hubs", headers=token_headers)
        assert resp.status_code == 200, resp.text
        return sorted(h["name"] for h in resp.json())

    # The first registrant is a member of the starter hub and of the hub they created.
    assert len(await hub_names(auth_header(ctx["member_token"]))) == 2
    assert await hub_names(headers) == []

    own = await client.post("/hubs", headers=headers, json={"name": "Own hub"})
    assert own.status_code == 201, own.text
    resp = await client.post(
        f"{ctx['hub_url']}/members",
        headers=auth_header(ctx["member_token"]),
        json={"user_id": ctx["outsider"]["id"], "role": "viewer"},
    )
    assert resp.status_code == 200, resp.text

    assert await hub_names(headers) == ["Members only", "Own hub"]
    assert "Own hub" not in await hub_names(auth_header(ctx["member_token"]))


async def test_regular_user_cannot_access_admin_endpoints(client: AsyncClient):
    _, first_token = await _first_registrant(client)
    user = await create_user(client, first_token, "regular@example.com")
    user_token = await login(client, "regular@example.com")

    # regular user cannot list users
    resp = await client.get("/users", headers=auth_header(user_token))
    assert resp.status_code == 403

    # nor create users
    resp = await client.post(
        "/users",
        headers=auth_header(user_token),
        json={"email": "new@example.com", "password": "long-secure-password", "role": "admin"},
    )
    assert resp.status_code == 403

    # nor promote themselves
    resp = await client.patch(f"/users/{user['id']}", headers=auth_header(user_token), json={"role": "admin"})
    assert resp.status_code == 403
    assert (await client.get("/auth/me", headers=auth_header(user_token))).json()["role"] == "user"

    # regular user cannot create hub
    resp = await client.post("/hubs", headers=auth_header(user_token), json={"name": "X"})
    assert resp.status_code == 403

    # regular user cannot trigger reindex
    resp = await client.post("/admin/reindex", headers=auth_header(user_token))
    assert resp.status_code == 403


async def test_admin_can_access_admin_endpoints(client: AsyncClient):
    _, first_token = await _first_registrant(client)
    _, admin_token = await _system_administrator(client, first_token, "admin2@example.com")

    # admin can list users
    resp = await client.get("/users", headers=auth_header(admin_token))
    assert resp.status_code == 200

    # admin can create hub
    resp = await client.post("/hubs", headers=auth_header(admin_token), json={"name": "New Hub"})
    assert resp.status_code == 201

    # admin can trigger reindex
    resp = await client.post("/admin/reindex", headers=auth_header(admin_token))
    assert resp.status_code == 200
