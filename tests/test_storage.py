"""The attachment storage on disk, tested through its interface: upload_file, download_file, delete_file."""

import pytest

from course_work.services.storage import FileStorage


@pytest.fixture
def storage(tmp_path) -> FileStorage:
    return FileStorage(tmp_path / "attachments")


def files_under(tmp_path) -> list[str]:
    root = tmp_path / "attachments"
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")) if root.exists() else []


async def test_bytes_kept_under_a_path_are_read_back_from_it(storage: FileStorage, tmp_path):
    await storage.upload_file("hub/page/one", b"oolong")
    await storage.upload_file("hub/page/two", b"")

    assert await storage.download_file("hub/page/one") == b"oolong"
    assert await storage.download_file("hub/page/two") == b""
    assert files_under(tmp_path) == ["hub", "hub/page", "hub/page/one", "hub/page/two"]


async def test_keeping_bytes_under_a_path_again_replaces_them(storage: FileStorage, tmp_path):
    await storage.upload_file("hub/page/one", b"oolong")

    await storage.upload_file("hub/page/one", b"sencha")

    assert await storage.download_file("hub/page/one") == b"sencha"
    # Nothing half-written is left beside it.
    assert files_under(tmp_path) == ["hub", "hub/page", "hub/page/one"]


async def test_reading_a_path_with_no_bytes_fails(storage: FileStorage):
    with pytest.raises(FileNotFoundError):
        await storage.download_file("hub/page/nothing")


async def test_erased_bytes_are_gone_and_take_their_empty_directories_along(storage: FileStorage, tmp_path):
    await storage.upload_file("hub/page/one", b"oolong")
    await storage.upload_file("hub/page/two", b"sencha")
    await storage.upload_file("hub/other-page/three", b"assam")

    await storage.delete_file("hub/page/one")

    with pytest.raises(FileNotFoundError):
        await storage.download_file("hub/page/one")
    assert files_under(tmp_path) == ["hub", "hub/other-page", "hub/other-page/three", "hub/page", "hub/page/two"]

    await storage.delete_file("hub/page/two")

    assert files_under(tmp_path) == ["hub", "hub/other-page", "hub/other-page/three"]

    await storage.delete_file("hub/other-page/three")

    # The root itself stays.
    assert files_under(tmp_path) == []
    assert (tmp_path / "attachments").is_dir()


async def test_erasing_bytes_that_are_already_gone_is_not_a_failure(storage: FileStorage):
    await storage.delete_file("hub/page/never-there")

    await storage.upload_file("hub/page/one", b"oolong")
    await storage.delete_file("hub/page/one")
    await storage.delete_file("hub/page/one")


@pytest.mark.parametrize("path", ["../outside", "hub/../../outside", "/somewhere/else", "", "."])
async def test_a_path_that_leads_out_of_storage_is_refused(storage: FileStorage, tmp_path, path):
    (tmp_path / "outside").write_bytes(b"not an attachment")

    with pytest.raises(ValueError):
        await storage.upload_file(path, b"x")
    with pytest.raises(ValueError):
        await storage.download_file(path)
    with pytest.raises(ValueError):
        await storage.delete_file(path)

    assert (tmp_path / "outside").read_bytes() == b"not an attachment"
