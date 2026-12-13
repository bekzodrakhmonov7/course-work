"""Data keys for tests: lines of the data-keys file, each a key number and a fresh random key (ADR-0026).

tests/conftest.py gives the wiki one data key, numbered 1, in WIKI_DATA_KEYS, as development's `.env` may.
"""

import base64
import os


def new_key() -> str:
    """32 random bytes, as the data-keys file holds them."""
    return base64.b64encode(os.urandom(32)).decode()


def key_line(number: int, key: str | None = None) -> str:
    """One line of the data-keys file: the key number and the key, a fresh one unless given."""
    return f"{number} {key or new_key()}"


def with_a_newer_key(keys: str, number: int) -> str:
    """The data-keys file `keys` with a fresh key numbered `number` added, as the operator adds one."""
    return f"{keys.rstrip()}\n{key_line(number)}\n"
