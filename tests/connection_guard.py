"""A pytest plugin: a test fails when it opens a connection other than to the database and the local addresses, so a
new outbound call is caught by the suite. The pattern of the test of the password rule, applied to every test.

The connection is refused where it is attempted, and the test fails at its teardown as well, so code that swallows
the error does not hide it. A name looked up is counted as a connection to it.
"""

import ipaddress
import os
import socket
from asyncio import proactor_events
from urllib.parse import urlsplit

import pytest


class OutsideConnection(Exception):
    """A test opened a connection outside the database and the local addresses."""


def _local(host: str | None) -> bool:
    if host in (None, "", "localhost", urlsplit(os.environ.get("WIKI_DATABASE_URL", "")).hostname):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def guard_on_connections(request, monkeypatch):
    opened: list[str] = []

    def check(host, port) -> None:
        if isinstance(host, bytes):
            host = host.decode()
        if not _local(host):
            opened.append(f"{host}:{port}")
            raise OutsideConnection(f"{request.node.name} opened a connection to {host}:{port}")

    connect, connect_ex, getaddrinfo = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo
    sock_connect = proactor_events.BaseProactorEventLoop.sock_connect

    def guarded_connect(self, address):
        if isinstance(address, tuple):  # not a Unix socket's path
            check(*address[:2])
        return connect(self, address)

    def guarded_connect_ex(self, address):
        if isinstance(address, tuple):
            check(*address[:2])
        return connect_ex(self, address)

    def guarded_getaddrinfo(host, port, *args, **kwargs):
        check(host, port)
        return getaddrinfo(host, port, *args, **kwargs)

    async def guarded_sock_connect(self, sock, address):
        # Windows' event loop connects without socket.connect.
        if isinstance(address, tuple):
            check(*address[:2])
        return await sock_connect(self, sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    monkeypatch.setattr(proactor_events.BaseProactorEventLoop, "sock_connect", guarded_sock_connect)
    yield
    if opened:
        pytest.fail(
            f"{request.node.name} opened a connection to {', '.join(opened)}, "
            "outside the database and the local addresses",
            pytrace=False,
        )
