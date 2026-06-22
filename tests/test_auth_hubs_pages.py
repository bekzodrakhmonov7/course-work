import pytest
from unittest.mock import patch
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from course_work.config import get_settings
from course_work.database import Base
from course_work.deps import get_db
from course_work.main import create_app

# Set a valid JWT secret before any test runs (config requires min 32 chars)
import os
os.environ.setdefault("WIKI_JWT_SECRET_KEY", "a" * 64)
get_settings.cache_clear()


class FakeStorageService:
    """In-memory fake of StorageService for unit tests."""

    def __init__(self):
        self._files: dict[str, bytes] = {}

    async def upload_file(self, path: str, content: bytes, content_type: str) -> str:
        self._files[path] = content
        return path

    async def download_file(self, path: str) -> bytes:
        if path not in self._files:
            raise RuntimeError("File not found")
        return self._files[path]

    async def delete_file(self, path: str) -> None:
        self._files.pop(path, None)

    async def generate_signed_url(self, path, attachment_id, expires_in=900):
        return f"http://fake-supabase.test/download/{attachment_id}"


@pytest.fixture
async def fake_storage():
    return FakeStorageService()


@pytest.fixture
async def client():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_fk(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with testing_session() as session:
            yield session

    fake_storage = FakeStorageService()
    with patch("course_work.routers.attachments.get_storage_service", return_value=fake_storage), \
         patch("course_work.services.rag.indexer.get_storage_service", return_value=fake_storage):
        app = create_app()
        app.dependency_overrides[get_db] = override_get_db
        # Reset the rate limiter between tests so limits don't accumulate
        if hasattr(app.state, "limiter") and hasattr(app.state.limiter, "reset"):
            app.state.limiter.reset()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
            yield test_client

    await engine.dispose()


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
    assert admin["role"] == "superadmin"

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
    
    # 5. Generate signed URL: viewer succeeds
    signed_resp = await client.get(
        f"/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/signed-url",
        headers=auth_header(viewer_token),
    )
    assert signed_resp.status_code == 200
    signed_data = signed_resp.json()
    assert signed_data["url"].startswith("http://fake-supabase.test/download/")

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
    """Helper: create a superuser, a hub, and a page. Returns (hub_id, page_id, token)."""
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


async def test_attachment_upload_rejects_disallowed_content_type(client: AsyncClient):
    hub_id, page_id, token = await _setup_hub_with_page(client)
    files = {"file": ("evil.exe", b"\x4d\x5a" + b"\x00" * 100, "application/x-msdownload")}
    resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files=files,
    )
    assert resp.status_code == 415, resp.text
    assert "Unsupported" in resp.json()["detail"]


async def test_attachment_upload_rejects_oversized_image(client: AsyncClient):
    hub_id, page_id, token = await _setup_hub_with_page(client)
    # 11 MB image payload, exceeds the 10 MB image limit.
    oversized = b"\x89PNG\r\n\x1a\n" + b"\x00" * (11 * 1024 * 1024)
    files = {"file": ("big.png", oversized, "image/png")}
    resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files=files,
    )
    assert resp.status_code == 413, resp.text
    assert "too large" in resp.json()["detail"].lower()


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


async def test_attachment_filename_percent_sign_sanitized(client: AsyncClient):
    """VULN-001: Filenames with %2F should be sanitized to prevent path manipulation."""
    hub_id, page_id, token = await _setup_hub_with_page(client)
    files = {"file": ("evil%2Ftraversal.txt", b"plain text content", "text/plain")}
    resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files=files,
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    # The % should be replaced with _ to prevent URL-decoding path traversal
    assert "%" not in data["filename"]
    assert "evil_2Ftraversal.txt" == data["filename"]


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


async def test_create_page_writes_single_latest_version(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "V Test", "content": "first"},
    )
    assert page_resp.status_code == 201, page_resp.text
    page_id = page_resp.json()["id"]

    # PagePublic exposes latest_version_number (create = version 1).
    assert page_resp.json()["latest_version_number"] == 1

    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    assert versions.status_code == 200
    items = versions.json()
    assert len(items) == 1
    assert items[0]["version_number"] == 1
    assert items[0]["is_latest"] is True
    assert items[0]["title"] == "V Test"
    assert items[0]["content"] == "first"


async def test_update_page_flips_is_latest_and_preserves_old_snapshot(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Doc", "content": "original body"},
    )
    page_id = page_resp.json()["id"]

    update_resp = await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Doc v2", "content": "new body"},
    )
    assert update_resp.status_code == 200, update_resp.text
    # latest_version_number ticks to 2 on the updated PagePublic.
    assert update_resp.json()["latest_version_number"] == 2

    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    items = versions.json()
    assert [v["version_number"] for v in items] == [2, 1]

    # New version is latest; old version is not; old content/title preserved verbatim.
    v2 = next(v for v in items if v["version_number"] == 2)
    v1 = next(v for v in items if v["version_number"] == 1)
    assert v2["is_latest"] is True
    assert v2["title"] == "Doc v2"
    assert v2["content"] == "new body"
    assert v1["is_latest"] is False
    assert v1["title"] == "Doc"
    assert v1["content"] == "original body"


async def test_exactly_one_latest_version_after_multiple_updates(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Counter", "content": "0"},
    )
    page_id = page_resp.json()["id"]

    for n in (1, 2, 3):
        await client.patch(
            f"/hubs/{ctx['hub_id']}/pages/{page_id}",
            headers=auth_header(ctx["editor_token"]),
            json={"content": str(n)},
        )

    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    items = versions.json()
    # 1 (create) + 3 updates = 4 versions.
    assert len(items) == 4
    latest_rows = [v for v in items if v["is_latest"] is True]
    assert len(latest_rows) == 1
    assert latest_rows[0]["version_number"] == 4
    assert latest_rows[0]["content"] == "3"

    # Reader endpoint also reports latest_version_number = 4.
    read_resp = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert read_resp.json()["latest_version_number"] == 4


async def test_old_version_content_immutable_across_updates(client: AsyncClient):
    """Updating a page must never mutate prior page_versions rows."""
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Immutable", "content": "frozen"},
    )
    page_id = page_resp.json()["id"]

    await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"content": "changed"},
    )
    await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"content": "changed again"},
    )

    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    v1 = next(v for v in versions.json() if v["version_number"] == 1)
    # The original snapshot is untouched.
    assert v1["content"] == "frozen"
    assert v1["title"] == "Immutable"
    assert v1["is_latest"] is False


async def test_list_pages_does_not_populate_latest_version_number(client: AsyncClient):
    """list_pages leaves latest_version_number null — only single-page reads compute it."""
    ctx = await _setup_hub_with_editor(client)
    await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "List Test", "content": "x"},
    )
    listed = await client.get(
        f"/hubs/{ctx['hub_id']}/pages", headers=auth_header(ctx["editor_token"])
    )
    assert listed.status_code == 200
    pages = listed.json()
    assert len(pages) == 1
    # Field is absent (None) on the list endpoint to avoid per-page max() queries.
    assert pages[0].get("latest_version_number") in (None,)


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


async def test_no_op_update_does_not_create_new_version(client: AsyncClient):
    """Sending identical fields must not bump the version number."""
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Stable", "content": "body"},
    )
    page_id = page_resp.json()["id"]
    original_updated_at = page_resp.json()["updated_at"]

    # Send exactly the same title and content as the editor does when user saves unchanged.
    no_op = await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Stable", "content": "body"},
    )
    assert no_op.status_code == 200, no_op.text
    assert no_op.json()["latest_version_number"] == 1
    assert no_op.json()["updated_at"] == original_updated_at

    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    items = versions.json()
    assert len(items) == 1
    assert items[0]["version_number"] == 1
    assert items[0]["is_latest"] is True


async def test_only_changed_field_triggers_new_version(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "T", "content": "C"},
    )
    page_id = page_resp.json()["id"]

    # Change title only -> version bump.
    title_only = await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "T2", "content": "C"},
    )
    assert title_only.json()["latest_version_number"] == 2

    # Change content only -> version bump.
    content_only = await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "T2", "content": "C2"},
    )
    assert content_only.json()["latest_version_number"] == 3

    # Same title/content again -> no new version.
    no_op = await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "T2", "content": "C2"},
    )
    assert no_op.json()["latest_version_number"] == 3


async def test_setting_parent_id_to_same_value_is_no_op(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    parent = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Parent", "content": "p"},
    )
    parent_id = parent.json()["id"]

    child = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Child", "content": "c", "parent_id": parent_id},
    )
    child_id = child.json()["id"]

    # Re-assigning the same parent_id should not bump version.
    same_parent = await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{child_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"parent_id": parent_id},
    )
    assert same_parent.status_code == 200
    assert same_parent.json()["latest_version_number"] == 1

    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{child_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    assert len(versions.json()) == 1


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


async def test_restore_then_edit_appends_again(client: AsyncClient):
    """Restore v1 from v2, then edit -> v4; v2 remains intact (linear append)."""
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "First", "content": "one"},
    )
    page_id = page_resp.json()["id"]

    await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Second", "content": "two"},
    )
    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    v1 = next(v for v in versions.json() if v["version_number"] == 1)

    # Restore v1 -> v3
    await client.post(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions/{v1['id']}/restore",
        headers=auth_header(ctx["editor_token"]),
    )
    # Edit restored content -> v4
    edit = await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Fourth", "content": "four"},
    )
    assert edit.json()["latest_version_number"] == 4

    all_versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    rows = all_versions.json()
    v2 = next(r for r in rows if r["version_number"] == 2)
    v4 = next(r for r in rows if r["version_number"] == 4)
    assert v2["title"] == "Second"
    assert v2["content"] == "two"
    assert v2["is_latest"] is False
    assert v4["is_latest"] is True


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


async def test_delete_page_cascades_versions(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    page_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Parent", "content": "v1"},
    )
    page_id = page_resp.json()["id"]

    # Update the page to create a second version
    await client.patch(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Parent", "content": "v2"},
    )

    # Verify versions exist
    versions = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    assert len(versions.json()) == 2

    # Delete the page
    resp = await client.delete(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 204

    # Verify page is gone (404)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 404

    # Verify versions are gone (404 on the versions endpoint since page is gone)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{page_id}/versions",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 404


async def test_delete_page_with_child_pages(client: AsyncClient):
    ctx = await _setup_hub_with_editor(client)
    parent_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Parent", "content": "parent"},
    )
    parent_id = parent_resp.json()["id"]

    child_resp = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
        json={"title": "Child", "content": "child", "parent_id": parent_id},
    )
    child_id = child_resp.json()["id"]

    # Verify both pages exist
    pages = await client.get(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["editor_token"]),
    )
    assert len(pages.json()) == 2

    # Delete parent
    resp = await client.delete(
        f"/hubs/{ctx['hub_id']}/pages/{parent_id}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 204

    # Parent is gone
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{parent_id}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 404

    # Child is also gone (CASCADE on parent_id FK)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/pages/{child_id}",
        headers=auth_header(ctx["editor_token"]),
    )
    assert resp.status_code == 404


# ── My role tests ──────────────────────────────────────────────────────────

async def test_my_role_admin(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    # The first registered user is superuser; create a non-superuser admin.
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


async def test_my_role_superuser(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/my-role",
        headers=auth_header(ctx["admin_token"]),
    )
    assert resp.status_code == 200
    assert resp.json()["role"] is None
    assert resp.json()["global_role"] == "superadmin"


async def test_my_role_non_member(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    resp = await client.get(
        f"/hubs/{ctx['hub_id']}/my-role",
        headers=auth_header(ctx["outsider_token"]),
    )
    assert resp.status_code == 403


async def test_superadmin_cannot_be_demoted(client: AsyncClient):
    # First registered user is superadmin
    await register(client, "superadmin@example.com")
    superadmin_token = await login(client, "superadmin@example.com")
    superadmin_id = (await client.get("/auth/me", headers=auth_header(superadmin_token))).json()["id"]

    # Attempt to demote self -> forbidden
    resp = await client.patch(
        f"/users/{superadmin_id}",
        headers=auth_header(superadmin_token),
        json={"role": "admin"},
    )
    assert resp.status_code == 403


async def test_superadmin_cannot_be_disabled(client: AsyncClient):
    await register(client, "superadmin@example.com")
    superadmin_token = await login(client, "superadmin@example.com")
    superadmin_id = (await client.get("/auth/me", headers=auth_header(superadmin_token))).json()["id"]

    # Promote a second user to admin; admin tries to disable superadmin -> forbidden
    admin_user = await create_user(client, superadmin_token, "admin2@example.com")
    await client.patch(
        f"/users/{admin_user['id']}",
        headers=auth_header(superadmin_token),
        json={"role": "admin"},
    )
    admin_token = await login(client, "admin2@example.com")

    resp = await client.patch(
        f"/users/{superadmin_id}",
        headers=auth_header(admin_token),
        json={"is_active": False},
    )
    assert resp.status_code == 403


async def test_admin_cannot_change_roles(client: AsyncClient):
    # superadmin creates an admin and a regular user
    await register(client, "superadmin@example.com")
    superadmin_token = await login(client, "superadmin@example.com")

    admin_user = await create_user(client, superadmin_token, "admin2@example.com")
    # promote to admin
    await client.patch(
        f"/users/{admin_user['id']}",
        headers=auth_header(superadmin_token),
        json={"role": "admin"},
    )
    admin_token = await login(client, "admin2@example.com")

    regular_user = await create_user(client, superadmin_token, "regular@example.com")

    # admin tries to promote regular user -> forbidden
    resp = await client.patch(
        f"/users/{regular_user['id']}",
        headers=auth_header(admin_token),
        json={"role": "admin"},
    )
    assert resp.status_code == 403


async def test_superadmin_can_promote_to_admin(client: AsyncClient):
    await register(client, "superadmin@example.com")
    superadmin_token = await login(client, "superadmin@example.com")
    user = await create_user(client, superadmin_token, "regular@example.com")

    resp = await client.patch(
        f"/users/{user['id']}",
        headers=auth_header(superadmin_token),
        json={"role": "admin"},
    )
    assert resp.status_code == 200
    assert resp.json()["role"] == "admin"


async def test_admin_can_create_user_but_not_with_elevated_role(client: AsyncClient):
    await register(client, "superadmin@example.com")
    superadmin_token = await login(client, "superadmin@example.com")
    admin_user = await create_user(client, superadmin_token, "admin2@example.com")
    await client.patch(
        f"/users/{admin_user['id']}",
        headers=auth_header(superadmin_token),
        json={"role": "admin"},
    )
    admin_token = await login(client, "admin2@example.com")

    # admin can create a regular user
    resp = await client.post(
        "/users",
        headers=auth_header(admin_token),
        json={"email": "newuser@example.com", "password": "long-secure-password", "full_name": "New"},
    )
    assert resp.status_code == 201
    assert resp.json()["role"] == "user"

    # admin cannot create a user with admin role
    resp = await client.post(
        "/users",
        headers=auth_header(admin_token),
        json={"email": "newadmin@example.com", "password": "long-secure-password", "role": "admin"},
    )
    assert resp.status_code == 403


async def test_regular_user_cannot_access_admin_endpoints(client: AsyncClient):
    await register(client, "superadmin@example.com")
    superadmin_token = await login(client, "superadmin@example.com")
    user = await create_user(client, superadmin_token, "regular@example.com")
    user_token = await login(client, "regular@example.com")

    # regular user cannot list users
    resp = await client.get("/users", headers=auth_header(user_token))
    assert resp.status_code == 403

    # regular user cannot create hub
    resp = await client.post("/hubs", headers=auth_header(user_token), json={"name": "X"})
    assert resp.status_code == 403

    # regular user cannot trigger reindex
    resp = await client.post("/admin/reindex", headers=auth_header(user_token))
    assert resp.status_code == 403


async def test_admin_can_access_admin_endpoints(client: AsyncClient):
    await register(client, "superadmin@example.com")
    superadmin_token = await login(client, "superadmin@example.com")
    admin_user = await create_user(client, superadmin_token, "admin2@example.com")
    await client.patch(
        f"/users/{admin_user['id']}",
        headers=auth_header(superadmin_token),
        json={"role": "admin"},
    )
    admin_token = await login(client, "admin2@example.com")

    # admin can list users
    resp = await client.get("/users", headers=auth_header(admin_token))
    assert resp.status_code == 200

    # admin can create hub
    resp = await client.post("/hubs", headers=auth_header(admin_token), json={"name": "New Hub"})
    assert resp.status_code == 201

    # admin can trigger reindex
    resp = await client.post("/admin/reindex", headers=auth_header(admin_token))
    assert resp.status_code == 200


