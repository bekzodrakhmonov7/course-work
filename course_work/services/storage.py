"""Attachment storage on the local disk: the bytes of each attachment in a file of its own.

Why the disk, and not the database or an object store, is in docs/adr/0003. Each file is encrypted with the newest
data key, bound to its path (docs/adr/0026).
"""

import asyncio
import os
from functools import lru_cache
from pathlib import Path

from course_work.config import get_settings
from course_work.data_keys import DataKeys, DecryptionRefused

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class FileStorage:
    """Keeps bytes in files under `root`, each under a path such as "a/b/c".

    A path names a file below `root` and nothing else: one that would lead out
    of it is refused with `ValueError`. Directories are made as needed and
    removed again when the last file in them is erased, so `root` holds
    nothing but bytes that are in use.

    The bytes are encrypted on disk with the newest of `data_keys`, for their path: a file read back is decrypted
    with the key it names, and one that is not encrypted, names a key no longer there or was encrypted for another
    path is refused with the `DecryptionRefused` that says which.

    Disk work runs off the event loop. Any method may raise `OSError`.
    """

    def __init__(self, root: Path, data_keys: DataKeys):
        self._root = root.resolve()
        self._data_keys = data_keys

    async def upload_file(self, path: str, content: bytes) -> None:
        """Keep `content` under `path`, replacing what was there. It is there whole or not at all."""
        await asyncio.to_thread(self._write, path, content)

    async def download_file(self, path: str) -> bytes:
        """The bytes under `path`; `FileNotFoundError` if there are none, `DecryptionRefused` if they cannot be read."""
        return await asyncio.to_thread(self._read, path)

    async def re_encrypt(self) -> int:
        """Re-encrypt to the newest data key every file not already under it, each replaced whole; how many were.

        A run stopped halfway is run again. Raises the `DecryptionRefused` of the first file that cannot be read, its
        message naming the file's path, having re-encrypted those before it.
        """
        return await asyncio.to_thread(self._re_encrypt)

    async def delete_file(self, path: str) -> None:
        """Erase the bytes under `path`. Bytes that are already gone count as erased."""
        await asyncio.to_thread(self._erase, path)

    def _file(self, path: str) -> Path:
        file = (self._root / path).resolve()
        if file == self._root or not file.is_relative_to(self._root):
            raise ValueError(f"Not a path inside attachment storage: {path!r}")
        return file

    def _place(self, file: Path) -> str:
        # The path as the storage knows it, however it was spelled.
        return file.relative_to(self._root).as_posix()

    def _read(self, path: str) -> bytes:
        file = self._file(path)
        return self._data_keys.decrypt(file.read_bytes(), self._place(file))

    def _write(self, path: str, content: bytes) -> None:
        file = self._file(path)
        content = self._data_keys.encrypt(content, self._place(file))
        partial = file.with_name(file.name + ".partial")
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(content)
        except FileNotFoundError:
            # An erase elsewhere removed the directory, just emptied, between the two steps.
            file.parent.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(content)
        os.replace(partial, file)

    def _re_encrypt(self) -> int:
        done = 0
        for file in sorted(self._root.rglob("*")):
            # A file half written by a write that was stopped is not one of the bytes kept.
            if not file.is_file() or file.name.endswith(".partial"):
                continue
            place = self._place(file)
            content = file.read_bytes()
            try:
                if self._data_keys.number_of(content) == self._data_keys.newest:
                    continue
                content = self._data_keys.decrypt(content, place)
            except DecryptionRefused as refusal:
                refusal.args = (f"The attachment file {place}: {refusal}",)
                raise
            self._write(place, content)
            done += 1
        return done

    def _erase(self, path: str) -> None:
        file = self._file(path)
        file.unlink(missing_ok=True)
        for directory in file.parents:
            if directory == self._root:
                break
            try:
                directory.rmdir()
            except OSError:
                break  # not empty: other bytes live there


@lru_cache
def get_storage_service() -> FileStorage:
    """The wiki's attachment storage, under WIKI_ATTACHMENTS_DIR, encrypted with the data keys."""
    settings = get_settings()
    root = Path(settings.attachments_dir)
    return FileStorage(root if root.is_absolute() else _PROJECT_ROOT / root, settings.required_data_keys())
