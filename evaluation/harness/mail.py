"""The mail catcher (Mailpit) of the evaluation installation, read through its API: where the harness finds the links
the wiki emails, since an invitation's link reaches nobody any other way."""

from __future__ import annotations

import re
import time
from collections.abc import Callable

import httpx


def _pattern(link: str) -> re.Pattern:
    # A link token is `secrets.token_urlsafe` (course_work/security.py).
    return re.compile(re.escape(link) + r"\?token=([A-Za-z0-9_-]+)")


class MailCatcher:
    def __init__(
        self,
        url: str = "http://127.0.0.1:8025",
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = httpx.Client(base_url=url.rstrip("/"), transport=transport, timeout=30.0)
        self._sleep = sleep

    def invitation_token(self, email: str, *, tries: int = 30) -> str:
        """The token of the newest invitation link emailed to `email`; waits a little for the message to arrive."""
        try:
            return self.token(email, "accept-invitation", tries=tries)
        except RuntimeError:
            raise RuntimeError(f"No invitation to {email} arrived in the mail catcher") from None

    def token(self, email: str, link: str, *, seen: set[str] = frozenset(), tries: int = 30) -> str:
        """The token of the newest link to `link` ("accept-invitation", "unlock", "reset-password") emailed to `email`
        and not among `seen`; waits a little for the message to arrive."""
        pattern = _pattern(link)
        for _ in range(tries):
            found = self._client.get("/api/v1/search", params={"query": f'to:"{email}"'})
            found.raise_for_status()
            for message in found.json().get("messages") or []:
                body = self._client.get(f"/api/v1/message/{message['ID']}")
                body.raise_for_status()
                content = body.json()
                match = pattern.search(f"{content.get('Text', '')}\n{content.get('HTML', '')}")
                if match and match.group(1) not in seen:
                    return match.group(1)
            self._sleep(2)
        raise RuntimeError(f"No {link} link to {email} arrived in the mail catcher")
