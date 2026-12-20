"""Whom the wiki believes when a provider answers over TLS (docs/adr/0030).

In an installation the local model runtime and the two TEI services answer the other containers only over TLS, each
with a certificate issued by the installation's internal authority (`make secrets`). `WIKI_INTERNAL_CA_FILE` names that
authority's certificate, and the wiki's own clients of providers (Ollama, TEI, and the question whether a provider
serves a model) then believe it beside the public authorities; they believe no certificate unchecked, and none
falls back to plain HTTP. Without the setting, as in development, only the public authorities are believed.
"""

import ssl
from functools import cache

import certifi

from course_work.config import get_settings


class InternalAuthorityUnreadable(RuntimeError):
    """The file `WIKI_INTERNAL_CA_FILE` names is missing or holds no certificate. Says the file."""


def verification() -> ssl.SSLContext | bool:
    """What an HTTP client of a provider is given as `verify`: the public authorities, and the internal authority
    where the installation names one. `InternalAuthorityUnreadable` for a file named that cannot be used."""
    file = get_settings().internal_ca_file
    return True if file is None else _believing(str(file))


@cache
def _believing(file: str) -> ssl.SSLContext:
    # The public authorities as the HTTP library itself knows them, so that a cloud provider is checked as before.
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        context.load_verify_locations(cafile=file)
    except (OSError, ssl.SSLError) as error:
        raise InternalAuthorityUnreadable(
            f"The internal authority's certificate {file} named by WIKI_INTERNAL_CA_FILE is missing or is not a "
            f"certificate ({type(error).__name__})."
        ) from None
    return context
