"""Attachment storage on the local disk: the bytes of each attachment in a file of its own.

Why the disk, and not the database or an object store, is in docs/adr/0003.
"""

import asyncio
import os
from functools import lru_cache
from pathlib import Path

from course_work.config import get_settings

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class FileStorage:
    """Keeps bytes in files under `root`, each under a path such as "a/b/c".

    A path names a file below `root` and nothing else: one that would lead out
    of it is refused with `ValueError`. Directories are made as needed and
    removed again when the last file in them is erased, so `root` holds
    nothing but bytes that are in use.

    Disk work runs off the event loop. Any method may raise `OSError`.
    """

    def __init__(self, root: Path):
        self._root = root.resolve()

    async def upload_file(self, path: str, content: bytes) -> None:
        """Keep `content` under `path`, replacing what was there. It is there whole or not at all."""
        await asyncio.to_thread(self._write, path, content)

    async def download_file(self, path: str) -> bytes:
        """The bytes under `path`; `FileNotFoundError` if there are none."""
        return await asyncio.to_thread(self._file(path).read_bytes)

    async def delete_file(self, path: str) -> None:
        """Erase the bytes under `path`. Bytes that are already gone count as erased."""
        await asyncio.to_thread(self._erase, path)

    def _file(self, path: str) -> Path:
        file = (self._root / path).resolve()
        if file == self._root or not file.is_relative_to(self._root):
            raise ValueError(f"Not a path inside attachment storage: {path!r}")
        return file

    def _write(self, path: str, content: bytes) -> None:
        file = self._file(path)
        partial = file.with_name(file.name + ".partial")
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(content)
        except FileNotFoundError:
            # An erase elsewhere removed the directory, just emptied, between the two steps.
            file.parent.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(content)
        os.replace(partial, file)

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
    """The wiki's attachment storage, under WIKI_ATTACHMENTS_DIR."""
    root = Path(get_settings().attachments_dir)
    return FileStorage(root if root.is_absolute() else _PROJECT_ROOT / root)
