"""The attachment storage on disk, tested through its interface: upload_file, download_file, delete_file.

The files are encrypted with the data keys (ADR-0026); what is on disk is read here only to see that it shows nothing.
"""

import pytest

from course_work.data_keys import DataKeys, KeyNotInTheFile, NotAuthentic, NotEncrypted
from course_work.services.storage import FileStorage
from tests.data_keys import key_line, with_a_newer_key

KEYS = key_line(1)


@pytest.fixture
def storage(tmp_path) -> FileStorage:
    return FileStorage(tmp_path / "attachments", DataKeys.parse(KEYS))


def files_under(tmp_path) -> list[str]:
    root = tmp_path / "attachments"
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")) if root.exists() else []


async def test_bytes_kept_under_a_path_are_read_back_from_it(storage: FileStorage, tmp_path):
    await storage.upload_file("hub/page/one", b"oolong")
    await storage.upload_file("hub/page/two", b"")

    assert await storage.download_file("hub/page/one") == b"oolong"
    assert await storage.download_file("hub/page/two") == b""
    assert files_under(tmp_path) == ["hub", "hub/page", "hub/page/one", "hub/page/two"]


async def test_bytes_on_disk_are_encrypted(storage: FileStorage, tmp_path):
    content = b"The onboarding checklist: badge, laptop, the oolong in the kitchen."

    await storage.upload_file("hub/page/one", content)

    on_disk = (tmp_path / "attachments" / "hub/page/one").read_bytes()
    assert b"oolong" not in on_disk
    assert b"onboarding" not in on_disk
    assert await storage.download_file("hub/page/one") == content


async def test_keeping_bytes_under_a_path_again_replaces_them(storage: FileStorage, tmp_path):
    await storage.upload_file("hub/page/one", b"oolong")

    await storage.upload_file("hub/page/one", b"sencha")

    assert await storage.download_file("hub/page/one") == b"sencha"
    # Nothing half-written is left beside it.
    assert files_under(tmp_path) == ["hub", "hub/page", "hub/page/one"]


async def test_a_write_that_fails_before_taking_its_place_leaves_the_bytes_before_and_nothing_beside_them(
    storage: FileStorage, tmp_path, monkeypatch
):
    await storage.upload_file("hub/page/one", b"oolong")

    def disk_full(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("course_work.services.storage.os.replace", disk_full)
    with pytest.raises(OSError):
        await storage.upload_file("hub/page/one", b"sencha")
    monkeypatch.undo()

    assert await storage.download_file("hub/page/one") == b"oolong"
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


async def test_a_file_written_under_an_older_key_is_read_after_a_newer_key_is_added(tmp_path):
    root = tmp_path / "attachments"
    await FileStorage(root, DataKeys.parse(KEYS)).upload_file("hub/page/one", b"oolong")

    rotated = FileStorage(root, DataKeys.parse(with_a_newer_key(KEYS, 2)))

    assert await rotated.download_file("hub/page/one") == b"oolong"
    # What is written now is under the newer key: the older one alone no longer reads it.
    await rotated.upload_file("hub/page/two", b"sencha")
    with pytest.raises(KeyNotInTheFile) as refusal:
        await FileStorage(root, DataKeys.parse(KEYS)).download_file("hub/page/two")
    assert refusal.value.number == 2


async def test_a_file_that_is_not_encrypted_is_refused(storage: FileStorage, tmp_path):
    placed = tmp_path / "attachments" / "hub/page/one"
    placed.parent.mkdir(parents=True)
    placed.write_bytes(b"placed in the volume by hand")

    with pytest.raises(NotEncrypted):
        await storage.download_file("hub/page/one")


async def test_an_encrypted_file_moved_to_another_path_is_refused(storage: FileStorage, tmp_path):
    root = tmp_path / "attachments"
    await storage.upload_file("hub/page/one", b"oolong")
    await storage.upload_file("hub/page/two", b"sencha")

    (root / "hub/page/one").replace(root / "hub/page/two")

    with pytest.raises(NotAuthentic):
        await storage.download_file("hub/page/two")
