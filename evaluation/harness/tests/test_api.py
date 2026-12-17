"""The harness's client of the public API and of the mail catcher, against invented answers."""

import json

import httpx
import pytest

from evaluation.harness.api import ApiError, Wiki, events_of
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


def test_a_question_is_sent_to_its_chat_session_and_its_events_are_read_as_they_arrive():
    seen = []
    body = "event: x\n" + "".join(f"data: {json.dumps(e)}\n\n" for e in ({"type": "token"}, {"type": "done"}))

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    wiki, _ = wiki_answering(handler)
    with wiki.session().ask("c1", "Where?") as answer:
        assert answer.status_code == 200
        assert [e["type"] for e in events_of(answer)] == ["token", "done"]
    assert seen[0].url.path == "/api/chat/sessions/c1/messages"
    assert json.loads(seen[0].content) == {"content": "Where?"}


def test_a_question_refused_by_a_limit_is_given_back_not_sent_again():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, json={"code": "question_rate"}, headers={"retry-after": "7"})

    wiki, clock = wiki_answering(handler)
    with wiki.session().ask("c1", "Where?") as answer:
        assert answer.status_code == 429
    assert len(calls) == 1 and 7 not in clock.slept


def test_a_raw_request_gives_back_any_status_read_whole_and_never_waits_it_out():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, json={"code": "address_rate"}, headers={"retry-after": "7"})

    wiki, clock = wiki_answering(handler)
    response = wiki.session().raw("POST", "/auth/token", data={})
    assert (response.status_code, response.json()) == (429, {"code": "address_rate"})
    assert len(calls) == 1 and 7 not in clock.slept


def test_an_attempt_gives_back_its_status_and_body_and_leaves_a_taken_questions_answer_unread():
    answers = iter([
        httpx.Response(429, json={"code": "question_rate", "detail": "Too many."}, headers={"retry-after": "7"}),
        httpx.Response(413, text="Too large."),
        httpx.Response(200, headers={"content-type": "text/event-stream"}, content=iter([b"data: {}\n\n"])),
    ])
    wiki, clock = wiki_answering(lambda request: next(answers))
    session = wiki.session()

    refused, too_large, taken = (session.attempt("POST", "/chat/sessions/c/messages", json={}) for _ in range(3))
    assert (refused["status"], refused["body"]) == (429, {"code": "question_rate", "detail": "Too many."})
    assert (too_large["status"], too_large["body"]) == (413, "Too large.")
    assert (taken["status"], taken["body"]) == (200, None)
    assert taken["at"].endswith("Z") and 7 not in clock.slept


@pytest.mark.parametrize("acknowledged, posted", [(False, 1), (True, 0)])
def test_the_ai_notice_is_acknowledged_with_its_version_and_period_only_when_it_is_not_yet(acknowledged, posted):
    seen = []

    def handler(request):
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"acknowledged": acknowledged, "version": 3, "kept_days": 30})
        return httpx.Response(204)

    wiki, _ = wiki_answering(handler)
    wiki.session().acknowledge_notice()
    acknowledgments = [r for r in seen if r.method == "POST"]
    assert len(acknowledgments) == posted
    if posted:
        assert acknowledgments[0].url.path == "/api/ai-notice/acknowledgments"
        assert json.loads(acknowledgments[0].content) == {"version": 3, "kept_days": 30}


@pytest.mark.parametrize("end", ["done", "held", "rejected", "failed"])
def test_waiting_for_indexing_reads_the_page_until_its_version_ends(end):
    states = iter([None, "queued", "running", end])
    wiki, clock = wiki_answering(lambda request: httpx.Response(200, json={"index_status": {"state": next(states)}}))

    assert wiki.session().wait_indexed("/hubs/h/pages/p", timeout=60, every=5) == [end]
    assert clock.slept.count(5) == 3


def test_waiting_for_indexing_gives_up_after_its_timeout_with_the_state_it_last_read():
    wiki, clock = wiki_answering(lambda request: httpx.Response(200, json={"index_status": {"state": "queued"}}))

    assert wiki.session().wait_indexed("/hubs/h/pages/p", timeout=12, every=5) == ["queued"]
    assert clock.now == pytest.approx(15, abs=0.1)


@pytest.mark.parametrize("second, reads", [(["queued", "done"], 2), (["queued", "held"], 2), (["failed"], 1)])
def test_waiting_for_several_pages_ends_once_all_are_made_current_or_any_ends_otherwise(second, reads):
    states = {"/api/hubs/h/pages/a": iter(["running", "done"]), "/api/hubs/h/pages/b": iter(second)}
    wiki, clock = wiki_answering(
        lambda request: httpx.Response(200, json={"index_status": {"state": next(states[request.url.path])}}))

    got = wiki.session().wait_indexed("/hubs/h/pages/a", "/hubs/h/pages/b", timeout=60, every=15)
    assert got == [["running", "done"][reads - 1], second[-1]] and clock.slept.count(15) == reads - 1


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


def test_a_session_ended_after_12_hours_signs_in_again_once_and_sends_the_request_again():
    seen = []
    cookies = iter(["session=first", "session=second"])

    def handler(request):
        seen.append((request.url.path, request.headers.get("cookie")))
        if request.url.path == "/api/auth/token":
            return httpx.Response(200, json={}, headers={"set-cookie": f"{next(cookies)}; Path=/"})
        if request.headers.get("cookie") == "session=first" and len(seen) > 2:
            return httpx.Response(401, json={"detail": "Session ended"})
        return httpx.Response(200, json={"ok": True})

    wiki, _ = wiki_answering(handler)
    session = wiki.sign_in("a@x.test", "a long password")
    assert session.get("/admin/indexing") == {"ok": True}
    assert session.get("/admin/indexing") == {"ok": True}

    assert [path for path, _ in seen] == [
        "/api/auth/token", "/api/admin/indexing", "/api/admin/indexing", "/api/auth/token", "/api/admin/indexing"
    ]
    assert seen[-1][1] == "session=second"


def test_a_session_that_does_not_know_its_password_or_is_refused_again_raises_the_401():
    wiki, _ = wiki_answering(lambda request: httpx.Response(401, json={"detail": "Not signed in"}))
    with pytest.raises(ApiError) as refused:
        wiki.session().get("/auth/me")
    assert refused.value.status == 401

    def handler(request):
        if request.url.path == "/api/auth/token":
            return httpx.Response(200, json={})
        return httpx.Response(401, json={"detail": "Not signed in"})

    wiki, _ = wiki_answering(handler)
    session = wiki.sign_in("a@x.test", "a long password")
    with pytest.raises(ApiError) as refused:
        session.get("/auth/me")
    assert refused.value.status == 401


def test_an_invitation_accepted_with_the_email_given_signs_in_again_when_its_session_ended():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if request.url.path == "/api/auth/me" and seen.count("/api/auth/token") == 0:
            return httpx.Response(401, json={})
        return httpx.Response(200, json={})

    wiki, _ = wiki_answering(handler)
    session = wiki.accept_invitation("token", "A Person", "a long password", email="a@x.test")
    session.get("/auth/me")
    assert seen == ["/api/invitations/accept", "/api/auth/me", "/api/auth/token", "/api/auth/me"]
