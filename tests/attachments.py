import io
import zipfile

from httpx import AsyncClient

from tests.api import auth_header, run_the_worker
from tests.hubs import hub_with_a_page, hub_with_members


def office_file(main_part: str) -> bytes:
    """A Word, Excel or PowerPoint file: a ZIP archive whose main part says which."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        archive.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships/>')
        archive.writestr(main_part, '<?xml version="1.0"?><root/>')
    return buffer.getvalue()


PDF = b"%PDF-1.4\n%a pdf, by its first bytes"
DOCX = office_file("word/document.xml")
XLSX = office_file("xl/workbook.xml")
PPTX = office_file("ppt/presentation.xml")
# A legacy Word file: a compound file whose first sector after the header opens as Word's does.
DOC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504 + b"\xec\xa5\xc1\x00" + b"\x00" * 60
RTF = b"{\\rtf1\\ansi Oolong and sencha.}"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 16
GIF = b"GIF89a" + b"\x00" * 16
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16
# Every accepted extension, a file it names, and the content type the wiki keeps it under.
ACCEPTED = {
    "pdf": (PDF, "application/pdf"),
    "docx": (DOCX, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "doc": (DOC, "application/msword"),
    "xlsx": (XLSX, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "pptx": (PPTX, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "rtf": (RTF, "application/rtf"),
    "md": (b"# Tea\n\nOolong.", "text/markdown"),
    "txt": ("Улун и сенча.".encode(), "text/plain"),
    "csv": (b"tea,origin\noolong,Taiwan\n", "text/csv"),
    "json": (b'{"tea": "oolong"}', "application/json"),
    "yaml": (b"tea: oolong\n", "application/x-yaml"),
    "yml": (b"tea: oolong\n", "application/x-yaml"),
    "png": (PNG, "image/png"),
    "jpg": (JPEG, "image/jpeg"),
    "jpeg": (JPEG, "image/jpeg"),
    "gif": (GIF, "image/gif"),
    "webp": (WEBP, "image/webp"),
}


async def upload_place(client: AsyncClient):
    """Uploading to a fresh page as its hub's hub administrator, and listing what the page holds.

    `upload(name, data, declared)` sends one file under exactly that name, with
    `declared` as its Content-Type, or none when it is "". The form is written
    by hand, since httpx would percent-encode some characters of a name.
    """
    hub_id, page_id, token = await hub_with_a_page(client)
    url = f"/hubs/{hub_id}/pages/{page_id}/attachments"

    async def upload(name: str, data: bytes, declared: str = "application/octet-stream"):
        escaped = name.replace("\\", "\\\\").replace('"', '\\"')
        form = (
            b"--boundary\r\n"
            + f'Content-Disposition: form-data; name="file"; filename="{escaped}"\r\n'.encode()
            + (f"Content-Type: {declared}\r\n".encode() if declared else b"")
            + b"\r\n"
            + data
            + b"\r\n--boundary--\r\n"
        )
        return await client.post(
            url,
            headers={**auth_header(token), "Content-Type": "multipart/form-data; boundary=boundary"},
            content=form,
        )

    async def listed() -> list[dict]:
        return (await client.get(url, headers=auth_header(token))).json()

    return upload, listed


NOT_ACCEPTED = (
    "This type of file is not accepted. "
    "Accepted: pdf, docx, doc, xlsx, pptx, rtf, md, txt, csv, json, yaml, yml, png, jpg, jpeg, gif, webp."
)
DOES_NOT_MATCH = "The content of this file does not match its name."
NAME_NOT_VALID = "This file name is not valid."


def refused(response, status_code: int, reason: str) -> None:
    assert (response.status_code, response.json()) == (status_code, {"detail": reason}), response.text


REPORT_PDF = b"%PDF-1.4\n%quarterly report"


async def hub_with_an_attachment(client: AsyncClient, file=("report.pdf", REPORT_PDF, "application/pdf")) -> dict:
    """A hub with a hub administrator, an editor, a viewer and an outsider; the editor uploaded `file` to its page,
    and the worker has made it current."""
    ctx = await hub_with_members(client)
    pages_url = f"/hubs/{ctx['hub_id']}/pages"
    page = await client.post(pages_url, headers=auth_header(ctx["editor_token"]), json={"title": "Plans", "content": ""})
    assert page.status_code == 201, page.text
    attachments_url = f"{pages_url}/{page.json()['id']}/attachments"
    uploaded = await client.post(attachments_url, headers=auth_header(ctx["editor_token"]), files={"file": file})
    assert uploaded.status_code == 201, uploaded.text
    # Its first version is current, so that a viewer reads it too.
    await run_the_worker(client)
    return {
        **ctx,
        "attachments_url": attachments_url,
        "attachment_url": f"{attachments_url}/{uploaded.json()['id']}",
        "uploaded": uploaded.json(),
    }
