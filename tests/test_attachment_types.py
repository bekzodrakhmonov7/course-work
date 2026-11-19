"""The attachment type is told by the file name's extension and checked against the content (FR-07).

Every test uploads over HTTP as an editor and looks at what comes back. The
Content-Type an upload declares plays no part: the extension says what the
file is, and the bytes must be what the extension says.
"""

import io
import zipfile

import pytest
from httpx import AsyncClient

from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    _setup_hub_with_page,
    auth_header,
    client,
    fake_storage,
)


def _office(main_part: str) -> bytes:
    """A Word, Excel or PowerPoint file: a ZIP archive whose main part says which."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        archive.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships/>')
        archive.writestr(main_part, '<?xml version="1.0"?><root/>')
    return buffer.getvalue()


PDF = b"%PDF-1.4\n%a pdf, by its first bytes"
DOCX = _office("word/document.xml")
XLSX = _office("xl/workbook.xml")
PPTX = _office("ppt/presentation.xml")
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


async def _upload_place(client: AsyncClient):
    """Uploading to a fresh page as its hub's hub administrator, and listing what the page holds.

    `upload(name, data, declared)` sends one file under exactly that name, with
    `declared` as its Content-Type, or none when it is "". The form is written
    by hand, since httpx would percent-encode some characters of a name.
    """
    hub_id, page_id, token = await _setup_hub_with_page(client)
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


@pytest.mark.parametrize("declared", ["", "application/octet-stream", "image/png"])
async def test_a_markdown_file_is_accepted_as_markdown_whatever_content_type_the_upload_declares(
    client: AsyncClient, declared: str
):
    upload, _ = await _upload_place(client)

    uploaded = await upload("notes.md", b"# Tea\n\nOolong and sencha.", declared)

    assert uploaded.status_code == 201, uploaded.text
    assert (uploaded.json()["filename"], uploaded.json()["content_type"]) == ("notes.md", "text/markdown")


@pytest.mark.parametrize("extension", list(ACCEPTED))
async def test_every_accepted_extension_is_accepted_with_matching_content_and_kept_under_the_type_it_tells(
    client: AsyncClient, extension: str
):
    upload, listed = await _upload_place(client)
    data, content_type = ACCEPTED[extension]

    # The upload declares a type that is wrong for every one of them.
    uploaded = await upload(f"Tea.{extension.upper()}", data, "text/html")

    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["content_type"] == content_type
    assert uploaded.json()["file_size"] == len(data)
    assert [a["content_type"] for a in await listed()] == [content_type]


NOT_ACCEPTED = (
    "This type of file is not accepted. "
    "Accepted: pdf, docx, doc, xlsx, pptx, rtf, md, txt, csv, json, yaml, yml, png, jpg, jpeg, gif, webp."
)
DOES_NOT_MATCH = "The content of this file does not match its name."
NAME_NOT_VALID = "This file name is not valid."


def _refused(response, status_code: int, reason: str) -> None:
    assert (response.status_code, response.json()) == (status_code, {"detail": reason}), response.text


@pytest.mark.parametrize(
    "name, data, declared",
    [
        ("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>', "image/svg+xml"),
        ("page.html", b"<html><script>alert(1)</script></html>", "text/html"),
        ("page.htm", b"<html></html>", "text/plain"),
        ("feed.xml", b'<?xml version="1.0"?><feed/>', "text/plain"),
        ("setup.exe", b"MZ" + b"\x00" * 100, "application/pdf"),
        ("photos.zip", DOCX, "application/zip"),
    ],
)
async def test_an_extension_that_tells_no_accepted_type_is_refused_whatever_the_content(
    client: AsyncClient, name: str, data: bytes, declared: str
):
    upload, listed = await _upload_place(client)

    _refused(await upload(name, data, declared), 415, NOT_ACCEPTED)
    assert await listed() == []


@pytest.mark.parametrize(
    "extension", ["pdf", "docx", "doc", "xlsx", "pptx", "rtf", "png", "jpg", "jpeg", "gif", "webp"]
)
async def test_a_file_named_as_a_binary_type_without_its_content_is_refused(client: AsyncClient, extension: str):
    upload, listed = await _upload_place(client)
    declared = ACCEPTED[extension][1]
    a_program = b"MZ\x90\x00" + b"\x00" * 600

    _refused(await upload(f"tea.{extension}", b"plain text, no signature at all", declared), 415, DOES_NOT_MATCH)
    _refused(await upload(f"tea.{extension}", a_program, declared), 415, DOES_NOT_MATCH)
    assert await listed() == []


@pytest.mark.parametrize(
    "name, data",
    [
        ("sheet.xlsx", DOCX),
        ("slides.pptx", XLSX),
        ("letter.docx", PPTX),
        ("letter.docx", b"PK\x03\x04 not really an archive"),
        ("scan.pdf", PNG),
        ("pic.png", JPEG),
        ("pic.jpg", GIF),
        ("letter.doc", DOCX),
    ],
)
async def test_a_file_whose_content_is_of_another_accepted_type_than_its_name_says_is_refused(
    client: AsyncClient, name: str, data: bytes
):
    upload, listed = await _upload_place(client)

    _refused(await upload(name, data), 415, DOES_NOT_MATCH)
    assert await listed() == []


@pytest.mark.parametrize(
    "data",
    [
        b"<!DOCTYPE html><html><body><script>alert(1)</script></body></html>",
        b"\n  <html><body>tea</body></html>",
        b"<script>alert(document.cookie)</script>",
        b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
        "Улун".encode("cp1251"),
        b"oolong\xff\xfe sencha",
        b"oolong\x00sencha",
        PNG,
    ],
    ids=["html", "html after whitespace", "script", "svg as xml", "svg", "not utf-8", "broken utf-8", "nul byte", "png"],
)
async def test_a_file_named_as_text_that_holds_markup_or_is_not_utf_8_text_is_refused(client: AsyncClient, data: bytes):
    upload, listed = await _upload_place(client)

    _refused(await upload("notes.txt", data, "text/plain"), 415, DOES_NOT_MATCH)
    assert await listed() == []


@pytest.mark.parametrize("name", ["tea.csv", "tea.json", "tea.yaml"])
async def test_csv_json_and_yaml_that_open_as_markup_are_refused_as_plain_text_is(client: AsyncClient, name: str):
    upload, listed = await _upload_place(client)

    _refused(await upload(name, b"<html><body>tea</body></html>"), 415, DOES_NOT_MATCH)
    assert await listed() == []


@pytest.mark.parametrize(
    "data",
    [
        b'<p align="center">\n  <img src="logo.png">\n</p>\n\n# Tea',
        b"<div>\n\n# Tea\n\n</div>",
        b"<!-- generated -->\n# Tea",
        b"<a name=\"top\"></a>\n# Tea",
    ],
    ids=["centred paragraph", "div", "comment", "anchor"],
)
async def test_a_markdown_file_that_opens_with_html_is_accepted(client: AsyncClient, data: bytes):
    upload, listed = await _upload_place(client)

    uploaded = await upload("README.md", data)

    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["content_type"] == "text/markdown"
    assert len(await listed()) == 1


@pytest.mark.parametrize(
    "name, data",
    [
        ("notes.txt", "\ufeffУлун и сенча.".encode()),
        ("tea.csv", "\ufefftea,origin\noolong,Taiwan\n".encode()),
        ("broken.json", b'{"tea": "oolong",'),
        ("broken.yaml", b"tea: [oolong\n  - : :"),
        ("notes.md", b"Tea is < coffee, and 3 > 2."),
        ("notes.txt", b""),
    ],
    ids=["bom", "bom csv", "json not well-formed", "yaml not well-formed", "angle brackets", "empty"],
)
async def test_text_is_accepted_with_a_byte_order_mark_and_json_and_yaml_are_not_parsed(
    client: AsyncClient, name: str, data: bytes
):
    upload, _ = await _upload_place(client)

    uploaded = await upload(name, data)

    assert uploaded.status_code == 201, uploaded.text


@pytest.mark.parametrize(
    "name",
    [
        "   ",
        "notes",
        "notes.",
        ".txt",
        "x" * 252 + ".txt",
        "../notes.txt",
        "tea/notes.txt",
        "tea\\notes.txt",
        "tab\there.txt",
        "bell\x07.txt",
        "next line\x85.txt",
    ],
    ids=[
        "empty after trimming", "no extension", "empty extension", "nothing before the extension",
        "256 characters", "parent directory", "slash", "backslash", "tab", "control character",
        "c1 control character",
    ],
)
async def test_a_file_name_that_is_not_valid_is_refused_and_never_cleaned(client: AsyncClient, name: str):
    upload, listed = await _upload_place(client)

    _refused(await upload(name, b"oolong"), 400, NAME_NOT_VALID)
    assert await listed() == []


@pytest.mark.parametrize(
    "given, kept",
    [
        ("  notes.txt \t", "notes.txt"),
        ("x" * 251 + ".txt", "x" * 251 + ".txt"),
        ('CON: what? "tea" <1>.txt', 'CON: what? "tea" <1>.txt'),
        ("50%2Foff.txt", "50%2Foff.txt"),
        ("отчёт за май.txt", "отчёт за май.txt"),
    ],
    ids=["trimmed", "255 characters", "punctuation", "percent sign", "cyrillic and spaces"],
)
async def test_a_valid_file_name_is_kept_as_given_once_trimmed(client: AsyncClient, given: str, kept: str):
    upload, listed = await _upload_place(client)

    uploaded = await upload(given, b"oolong")

    assert uploaded.status_code == 201, uploaded.text
    assert [a["filename"] for a in await listed()] == [kept]


@pytest.mark.parametrize(
    "name, data, status_code, reason",
    [
        ("../logo.svg", b"<svg/>", 400, NAME_NOT_VALID),
        ("tea\\pic.png", b"no signature", 400, NAME_NOT_VALID),
        ("logo.svg", PNG, 415, NOT_ACCEPTED),
        ("page.html", b"<html></html>", 415, NOT_ACCEPTED),
    ],
    ids=["name before type", "name before content", "type, whatever the content", "type before content"],
)
async def test_a_file_gets_one_reason_the_name_judged_before_the_type_and_the_type_before_the_content(
    client: AsyncClient, name: str, data: bytes, status_code: int, reason: str
):
    upload, _ = await _upload_place(client)

    _refused(await upload(name, data), status_code, reason)
