"""The harness's client of the public API and of the mail catcher, against invented answers."""

import json

import httpx
import pytest

from evaluation.harness.api import ApiError, Wiki
from evaluation.harness.mail import MailCatcher


class Clock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def wiki_answering(handler, clock=None, per_minute=6000):
    clock = clock or Clock()
    return Wiki(
        "https://wiki.test/api",
        transport=httpx.MockTransport(handler),
        per_minute=per_minute,
        clock=clock,
        sleep=clock.sleep,
    ), clock


def test_a_request_that_changes_data_names_the_wikis_own_origin_and_the_session_keeps_its_cookie():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/api/auth/token":
            return httpx.Response(200, json={"set_up_due": False}, headers={"set-cookie": "session=abc; Path=/"})
        return httpx.Response(200, json={"email": "a@x.test"})

    wiki, _ = wiki_answering(handler)
    session = wiki.sign_in("a@x.test", "a long password")
    assert session.get("/auth/me") == {"email": "a@x.test"}

    sign_in, me = seen
    assert sign_in.headers["origin"] == "https://wiki.test"
    assert b"username=a%40x.test" in sign_in.content
    assert me.headers["cookie"] == "session=abc"


def test_a_refusal_by_the_limit_per_address_is_waited_out_and_the_request_sent_again():
    answers = iter(
        [
            httpx.Response(429, json={"code": "address_rate"}, headers={"retry-after": "7"}),
            httpx.Response(201, json={"id": "h"}),
        ]
    )
    wiki, clock = wiki_answering(lambda request: next(answers))

    assert wiki.session().post("/hubs", json={"name": "H"}) == {"id": "h"}
    assert 7 in clock.slept


def test_a_lockout_is_not_waited_out():
    wiki, _ = wiki_answering(lambda request: httpx.Response(429, json={"code": "lockout"}))

    with pytest.raises(ApiError) as refused:
        wiki.session().post("/auth/token", data={})
    assert refused.value.status == 429


def test_an_unexpected_status_is_raised_with_what_the_api_said():
    wiki, _ = wiki_answering(lambda request: httpx.Response(403, json={"detail": "Not a member"}))

    with pytest.raises(ApiError, match="Not a member"):
        wiki.session().get("/hubs/1")


def test_requests_are_spaced_to_stay_under_the_limit_per_address():
    wiki, clock = wiki_answering(lambda request: httpx.Response(200, json={}), per_minute=60)
    session = wiki.session()

    for _ in range(3):
        session.get("/auth/me")
    assert sum(clock.slept) == pytest.approx(2.0)


def test_the_invitation_token_is_read_from_the_newest_message_to_the_address():
    def handler(request):
        if request.url.path == "/api/v1/search":
            assert request.url.params["query"] == 'to:"ed@x.test"'
            return httpx.Response(200, json={"messages": [{"ID": "new"}, {"ID": "old"}]})
        assert request.url.path == "/api/v1/message/new"
        text = "Accept the invitation: https://wiki.test/accept-invitation?token=Ab-c_9x. Then choose your name."
        return httpx.Response(200, content=json.dumps({"Text": text, "HTML": ""}))

    mail = MailCatcher("http://mail.test", transport=httpx.MockTransport(handler))
    assert mail.invitation_token("ed@x.test") == "Ab-c_9x"


def test_an_unlock_or_reset_token_is_read_skipping_the_tokens_already_used():
    texts = {
        "new": "Unlock: https://wiki.test/unlock?token=second. Reset: https://wiki.test/reset-password?token=r1",
        "old": "Unlock: https://wiki.test/unlock?token=first",
    }

    def handler(request):
        if request.url.path == "/api/v1/search":
            return httpx.Response(200, json={"messages": [{"ID": "new"}, {"ID": "old"}]})
        return httpx.Response(200, content=json.dumps({"Text": texts[request.url.path.rsplit("/", 1)[1]], "HTML": ""}))

    mail = MailCatcher("http://mail.test", transport=httpx.MockTransport(handler), sleep=lambda s: None)
    assert mail.token("ed@x.test", "unlock") == "second"
    assert mail.token("ed@x.test", "reset-password") == "r1"
    with pytest.raises(RuntimeError):
        mail.token("ed@x.test", "unlock", seen={"second", "first"}, tries=2)
