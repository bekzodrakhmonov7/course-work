"""The data keys, and the one module that encrypts with them (ADR-0026).

The data keys are numbered keys of 32 random bytes, kept in a secret file of their own: one per line, the key number
and the key in base64. The newest, the one with the highest number, writes; any of them reads what it wrote.

What is encrypted is bound to its place (an authenticator's user, an attachment's storage path): it decrypts for that
place only, so a copy moved elsewhere is refused. Encrypted, it is a format marker, the key number, a random nonce and
the ciphertext of AES-256-GCM, with the place as associated data.
"""

import base64
import binascii
import os
import struct
from collections.abc import Iterator
from contextlib import contextmanager

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_LENGTH = 32
# What begins everything the data keys encrypted, and the version of the format.
MARKER = b"WDK1"
_NUMBER = struct.Struct(">I")
_NONCE_LENGTH = 12
_HEADER_LENGTH = len(MARKER) + _NUMBER.size + _NONCE_LENGTH
# AES-GCM's tag.
_TAG_LENGTH = 16


class MalformedDataKeys(ValueError):
    """The data keys cannot be read. Says what is wrong, by line, and never what a line holds."""


class DecryptionRefused(Exception):
    """Encrypted data the data keys do not decrypt for its place."""


class NotEncrypted(DecryptionRefused):
    """The data is not in the format the data keys write."""


class KeyNotInTheFile(DecryptionRefused):
    """The data names a key number the data-keys file does not hold."""

    def __init__(self, number: int):
        super().__init__(f"The data was encrypted with data key {number}, which the data-keys file does not hold.")
        self.number = number


class NotAuthentic(DecryptionRefused):
    """The data does not authenticate: changed, or encrypted for another place."""


class ItemRefused(DecryptionRefused):
    """A stored item the data keys refuse, named: the message is the item, then why. `refusal` is why."""

    def __init__(self, item: str, refusal: DecryptionRefused):
        super().__init__(f"{item}: {refusal}")
        self.refusal = refusal


@contextmanager
def naming(item: str) -> Iterator[None]:
    """Within it, a `DecryptionRefused` becomes the `ItemRefused` that names `item`."""
    try:
        yield
    except DecryptionRefused as refusal:
        raise ItemRefused(item, refusal) from refusal


class DataKeys:
    """The data keys of the wiki: encrypt bytes for a place, decrypt bytes for a place."""

    def __init__(self, keys: dict[int, bytes]):
        if not keys:
            raise MalformedDataKeys("they hold no key")
        self._ciphers = {number: AESGCM(key) for number, key in keys.items()}
        self.newest = max(keys)
        # The key numbers the file holds, lowest first.
        self.numbers = sorted(keys)

    @classmethod
    def parse(cls, text: str) -> "DataKeys":
        """The data keys as their file holds them. Blank lines and the whitespace around a line are left out.

        Raises `MalformedDataKeys`.
        """
        keys: dict[int, bytes] = {}
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            parts = line.split()
            if len(parts) != 2:
                raise MalformedDataKeys(f"line {line_number} is not a key number and a key")
            number_text, key_text = parts
            if not (number_text.isascii() and number_text.isdigit()) or not 0 < int(number_text) < 2**32:
                raise MalformedDataKeys(f"line {line_number} does not begin with a key number from 1 up")
            number = int(number_text)
            try:
                key = base64.b64decode(key_text, validate=True)
            except (binascii.Error, ValueError):
                raise MalformedDataKeys(f"the key of line {line_number} is not base64") from None
            if len(key) != KEY_LENGTH:
                raise MalformedDataKeys(f"the key of line {line_number} is not {KEY_LENGTH} bytes")
            if number in keys:
                raise MalformedDataKeys(f"key number {number} is given twice")
            keys[number] = key
        return cls(keys)

    def encrypt(self, data: bytes, place: str) -> bytes:
        """`data` encrypted with the newest key, for `place`."""
        nonce = os.urandom(_NONCE_LENGTH)
        header = MARKER + _NUMBER.pack(self.newest) + nonce
        return header + self._ciphers[self.newest].encrypt(nonce, data, place.encode())

    def number_of(self, data: bytes) -> int:
        """The number of the key `data` was encrypted with, as it names it. Raises `NotEncrypted`."""
        if not data.startswith(MARKER) or len(data) < _HEADER_LENGTH + _TAG_LENGTH:
            raise NotEncrypted("The data is not in the format the data keys write.")
        return _NUMBER.unpack_from(data, len(MARKER))[0]

    def decrypt(self, data: bytes, place: str) -> bytes:
        """What `encrypt` was given for `place`, with the key the data names.

        Raises `NotEncrypted`, `KeyNotInTheFile` or `NotAuthentic`.
        """
        number = self.number_of(data)
        cipher = self._ciphers.get(number)
        if cipher is None:
            raise KeyNotInTheFile(number)
        nonce = data[len(MARKER) + _NUMBER.size : _HEADER_LENGTH]
        try:
            return cipher.decrypt(nonce, data[_HEADER_LENGTH:], place.encode())
        except InvalidTag:
            raise NotAuthentic("The data does not authenticate for its place.") from None

    def re_encrypted(self, data: bytes, place: str) -> bytes | None:
        """`data` encrypted anew with the newest key, for `place`; None when the newest key encrypted it already.

        Raises what `decrypt` raises.
        """
        if self.number_of(data) == self.newest:
            return None
        return self.encrypt(self.decrypt(data, place), place)

    def __repr__(self) -> str:
        return f"DataKeys(numbers={sorted(self._ciphers)})"
