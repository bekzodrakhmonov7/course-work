"""Every test runs under a guard that fails it when it opens a connection other than to the database and the local
addresses (`tests/connection_guard.py`), so a new outbound call is caught by the suite."""

TESTS = '''
import asyncio
import socket


def test_a_connection_to_a_local_address_is_let_through():
    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(server.getsockname()):
            pass


def test_a_connection_outside():
    try:
        socket.create_connection(("203.0.113.5", 443), timeout=1)
    except Exception:
        pass  # code that swallows the error does not hide the connection


def test_a_connection_outside_from_the_event_loop():
    async def connect():
        await asyncio.open_connection("198.51.100.7", 80)

    asyncio.run(connect())


def test_a_name_looked_up_outside():
    socket.getaddrinfo("api.openai.com", 443)
'''


def test_a_test_that_opens_a_connection_outside_fails_naming_the_address(pytester):
    pytester.makepyfile(TESTS)

    result = pytester.runpytest("-p", "tests.connection_guard", "-p", "no:asyncio")

    # The three outside each fail at teardown, whatever the test did with the error; the local one passes.
    result.assert_outcomes(passed=2, failed=2, errors=3)
    result.stdout.fnmatch_lines_random(
        [
            "*test_a_connection_outside*opened a connection to 203.0.113.5:443*",
            "*test_a_connection_outside_from_the_event_loop*opened a connection to 198.51.100.7:80*",
            "*test_a_name_looked_up_outside*opened a connection to api.openai.com:443*",
        ]
    )
