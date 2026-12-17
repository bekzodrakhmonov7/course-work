"""The harness's client of the wiki's public API: the same routes, cookies and headers as the web client (Table 8,
decision 12 of the thesis), nothing else. Reused by every command of the harness.

    wiki = Wiki("https://localhost/api", verify="wiki-root.crt")
    admin = wiki.sign_in("admin@kestrava.example", password)
    hubs = admin.get("/admin/hubs")

Each `Session` holds one person's session cookie, and speaks for that person as the web client does: it asks a question
and reads its answer's events as they arrive, acknowledges the AI notice, waits for a page's version to be indexed.
Every request of every session of one `Wiki` is spaced so that
together they stay under the API's limit per client address (100 a minute); a refusal by that limit, or by a route's
own (sign-in, accepting an invitation: 5 a minute), is waited out and sent again. A sign-in lockout is not. A session
that knows its person's password (signed in, or an invitation accepted with the email given) signs in again once when
the API answers 401, and sends the request again: a session ends after 12 hours, and a load with the content scan on
takes longer (verification, ticket 04).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

# Below the API's default limit per address, 100 a minute, so that a load is rarely refused at all.
PER_MINUTE = 80
# How often a request refused by a limit is sent again before the harness gives up.
TRIES = 20
# The ends of a version's indexing: made current, held for review, rejected, failed.
INDEXING_ENDS = ("done", "held", "rejected", "failed")


class ApiError(RuntimeError):
    """The API answered with a status the harness did not expect."""

    def __init__(self, method: str, path: str, status: int, body: str) -> None:
        super().__init__(f"{method} {path}: {status} {body}")
        self.status = status
        self.body = body


class Wiki:
    """One installation, reached at `url` (the address of its API, e.g. https://localhost/api)."""

    def __init__(
        self,
        url: str,
        *,
        verify: bool | str = True,
        per_minute: int = PER_MINUTE,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 120.0,
    ) -> None:
        self.url = url.rstrip("/")
        parts = urlsplit(self.url)
        # The API takes a request that changes data only from the wiki's own pages: its Origin.
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self._verify = verify
        self._transport = transport
        self._timeout = timeout
        self._interval = 60.0 / per_minute
        self.clock = clock
        self.sleep = sleep
        self._next_at: float | None = None

    def session(self) -> Session:
        """A session of nobody yet: signing in or accepting an invitation through it makes it someone's."""
        client = httpx.Client(
            base_url=self.url,
            verify=self._verify,
            transport=self._transport,
            timeout=self._timeout,
            headers={"Origin": self.origin},
        )
        return Session(self, client)

    def sign_in(self, email: str, password: str) -> Session:
        session = self.session()
        session.post("/auth/token", data={"username": email, "password": password})
        session._credentials = (email, password)
        return session

    def accept_invitation(self, token: str, full_name: str, password: str, *, email: str | None = None) -> Session:
        session = self.session()
        session.post("/invitations/accept", json={"token": token, "full_name": full_name, "password": password})
        if email:
            session._credentials = (email, password)
        return session

    def _wait_for_turn(self) -> None:
        now = self.clock()
        if self._next_at is not None and now < self._next_at:
            self.sleep(self._next_at - now)
            now = self._next_at
        self._next_at = now + self._interval


class Session:
    """One person's session with the API."""

    def __init__(self, wiki: Wiki, client: httpx.Client) -> None:
        self._wiki = wiki
        self._client = client
        # (email, password) of a session that signs in again when its own has ended; None: it does not.
        self._credentials: tuple[str, str] | None = None

    def request(
        self,
        method: str,
        path: str,
        *,
        expect: tuple[int, ...] = (200, 201, 204),
        waited_out: Callable[[httpx.Response, float], None] | None = None,
        **kwargs,
    ) -> httpx.Response:
        """The response to a request, of a status of `expect`. A refusal by a limit is waited out and the request sent
        again, up to `TRIES` times; `waited_out` is first given each such refusal and the seconds it is waited for. A 401
        of a session that knows its password: signed in again once, and the request sent again."""
        signed_in_again = False
        for _ in range(TRIES):
            self._wiki._wait_for_turn()
            response = self._client.request(method, path, **kwargs)
            if response.status_code == 429 and _code(response) != "lockout":
                seconds = float(response.headers.get("retry-after", "60"))
                if waited_out:
                    waited_out(response, seconds)
                self._wiki.sleep(seconds)
                continue
            if (
                response.status_code == 401
                and 401 not in expect
                and self._credentials
                and not signed_in_again
                and path != "/auth/token"
            ):
                signed_in_again = True
                email, password = self._credentials
                self.request("POST", "/auth/token", data={"username": email, "password": password})
                continue
            if response.status_code not in expect:
                raise ApiError(method, path, response.status_code, response.text)
            return response
        raise ApiError(method, path, response.status_code, response.text)

    @contextmanager
    def stream(self, method: str, path: str, **kwargs) -> Iterator[httpx.Response]:
        """The response as it arrives, whatever its status: never sent again, a refusal by a limit included."""
        self._wiki._wait_for_turn()
        with self._client.stream(method, path, **kwargs) as response:
            yield response

    def raw(self, method: str, path: str, **kwargs) -> httpx.Response:
        """The response read whole, whatever its status: never waited out or sent again."""
        with self.stream(method, path, **kwargs) as response:
            response.read()
            return response

    @contextmanager
    def ask(self, chat_id: str, content: str) -> Iterator[httpx.Response]:
        """A question in a chat session: its response as it arrives, whatever its status, never sent again. Its events
        are read with `events_of`."""
        with self.stream("POST", f"/chat/sessions/{chat_id}/messages", json={"content": content}) as response:
            yield response

    def acknowledge_notice(self) -> None:
        """The AI notice acknowledged, as the web client asks before the first question; nothing when it already is."""
        notice = self.get("/ai-notice")
        if not notice["acknowledged"]:
            self.post("/ai-notice/acknowledgments", json={"version": notice["version"], "kept_days": notice["kept_days"]})

    def attempt(self, method: str, path: str, **kwargs) -> dict:
        """One request, whatever its status, never waited out or sent again: its status, its body (none for a question
        taken, whose answer is not waited for) and when it was sent."""
        at = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%S.%fZ}"
        with self.stream(method, path, **kwargs) as response:
            status = response.status_code
            if status == 200 and "text/event-stream" in response.headers.get("content-type", ""):
                body = None
            else:
                response.read()
                try:
                    body = response.json()
                except ValueError:
                    body = response.text[:2000]
        return {"status": status, "body": body, "at": at}

    def wait_indexed(self, *paths: str, timeout: float, every: float = 5.0) -> list[str | None]:
        """The index status of each page at `paths` once every one has ended (`INDEXING_ENDS`), any one has ended
        other than made current, or `timeout` seconds have passed; read every `every` seconds."""
        until = self._wiki.clock() + timeout
        while True:
            states = [(self.get(path).get("index_status") or {}).get("state") for path in paths]
            ended = [state for state in states if state in INDEXING_ENDS]
            if len(ended) == len(states) or any(state != "done" for state in ended) or self._wiki.clock() > until:
                return states
            self._wiki.sleep(every)

    def _json(self, response: httpx.Response):
        return response.json() if response.content else None

    def get(self, path: str, **kwargs):
        return self._json(self.request("GET", path, **kwargs))

    def post(self, path: str, **kwargs):
        return self._json(self.request("POST", path, **kwargs))

    def patch(self, path: str, **kwargs):
        return self._json(self.request("PATCH", path, **kwargs))

    def put(self, path: str, **kwargs):
        return self._json(self.request("PUT", path, **kwargs))

    def delete(self, path: str, **kwargs):
        return self._json(self.request("DELETE", path, **kwargs))

    def close(self) -> None:
        self._client.close()


def events_of(response: httpx.Response) -> Iterator[dict]:
    """The events of an answer as they arrive: each `data:` line of its stream, parsed."""
    for line in response.iter_lines():
        if line.startswith("data: "):
            yield json.loads(line.removeprefix("data: "))


def _code(response: httpx.Response) -> str | None:
    try:
        return response.json().get("code")
    except ValueError:
        return None
