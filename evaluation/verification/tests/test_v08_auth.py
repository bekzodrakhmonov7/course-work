"""The deciding functions of verification ticket 08 (evaluation/verification/v08_auth.py)."""

from evaluation.verification.v08_auth import (
    IDLE_S, LIFETIME_S, LOCKOUT_S, argon2_parameters, decide_api_csp, decide_argon2, decide_expiry,
    decide_fixed_headers, decide_lockout, decide_long_session, decide_page_csp, decide_session_cookie, decide_tokens,
    long_session_offsets, looks_like_jwt, nonce_of, redact_set_cookie, tokens_found,
)

PAGE = ("default-src 'self'; script-src 'self' 'nonce-abc=' 'strict-dynamic'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' blob:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'")


def test_the_wikis_page_policy_is_met_and_its_nonce_read():
    assert decide_page_csp(PAGE)["met"]
    assert nonce_of(PAGE) == "abc="


def test_a_page_policy_with_inline_scripts_another_host_or_framing_is_not():
    assert not decide_page_csp(PAGE.replace("'strict-dynamic'", "'unsafe-inline'"))["met"]
    assert not decide_page_csp(PAGE.replace("connect-src 'self'", "connect-src 'self' https://x.example"))["met"]
    assert not decide_page_csp(PAGE.replace("img-src 'self' blob:", "img-src *"))["met"]
    assert not decide_page_csp(PAGE.replace("frame-ancestors 'none'", "frame-ancestors *"))["met"]
    assert not decide_page_csp(PAGE.replace(" 'nonce-abc='", ""))["met"]


def test_the_apis_policy_and_the_attachments_sandbox_are_met():
    assert decide_api_csp("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                          "connect-src 'self'; frame-ancestors 'none'")["met"]
    assert decide_api_csp("sandbox; default-src 'none'")["met"]
    assert not decide_api_csp("default-src *")["met"]
    assert not decide_api_csp("default-src 'self'")["met"]  # framing allowed


def test_fixed_headers():
    good = {"x-frame-options": "DENY", "x-content-type-options": "nosniff", "referrer-policy": "same-origin",
            "strict-transport-security": "max-age=31536000"}
    assert decide_fixed_headers(good)["met"]
    for missing in good:
        h = dict(good)
        del h[missing]
        if missing == "x-frame-options":
            assert not decide_fixed_headers(h)["met"]
            h["content-security-policy"] = "frame-ancestors 'none'"
            assert decide_fixed_headers(h)["met"]
        else:
            assert not decide_fixed_headers(h)["met"]
    assert not decide_fixed_headers(good | {"strict-transport-security": "max-age=300"})["met"]


def test_session_cookie_attributes():
    c = "__Host-wiki_session=xyz; HttpOnly; Max-Age=43200; Path=/; SameSite=strict; Secure"
    d = decide_session_cookie(c)
    assert d["met"] and d["attributes"]["samesite"] == "strict" and d["name"] == "__Host-wiki_session"
    assert not decide_session_cookie("s=1; Path=/; Secure; SameSite=Lax")["met"]
    assert not decide_session_cookie("s=1; HttpOnly; SameSite=Lax")["met"]
    assert not decide_session_cookie("s=1; HttpOnly; Secure; SameSite=None")["met"]
    assert "xyz" not in redact_set_cookie(c)


def test_tokens():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2ln"
    assert looks_like_jwt(jwt)
    assert not looks_like_jwt("A" * 43)
    assert decide_tokens(["A" * 43, "B" * 43])["met"]
    assert not decide_tokens([jwt])["met"]
    assert not decide_tokens(["A" * 43, "A" * 43])["met"]
    assert not decide_tokens(["short"])["met"]
    assert not decide_tokens([])["met"]


def test_argon2():
    h = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA"
    assert argon2_parameters(h) == {"algorithm": "argon2id", "version": "v=19", "m": 65536, "t": 3, "p": 4}
    assert decide_argon2(h)["met"]
    assert not decide_argon2(h.replace("m=65536", "m=19456"))["met"]
    assert not decide_argon2(h.replace("argon2id", "argon2i"))["met"]
    assert not decide_argon2("$2b$12$abc")["met"]


def test_lockout_refused_just_before_and_accepted_just_after():
    attempts = [{"elapsed_s": 10, "accepted": False}, {"elapsed_s": LOCKOUT_S - 30, "accepted": False},
                {"elapsed_s": LOCKOUT_S + 30, "accepted": True}]
    assert decide_lockout(attempts)["met"]
    assert not decide_lockout([{**a, "accepted": True} if a["elapsed_s"] == 10 else a for a in attempts])["met"]
    assert not decide_lockout(attempts[:2])["met"]
    assert not decide_lockout([attempts[0], {"elapsed_s": LOCKOUT_S - 600, "accepted": False}, attempts[2]])["met"]


def test_idle_accepted_just_before_and_refused_just_after():
    assert decide_expiry([{"elapsed_s": IDLE_S - 30, "accepted": True}, {"elapsed_s": IDLE_S + 30, "accepted": False}],
                         limit_s=IDLE_S)["met"]
    assert not decide_expiry([{"elapsed_s": IDLE_S - 30, "accepted": True}, {"elapsed_s": IDLE_S + 30, "accepted": True}],
                             limit_s=IDLE_S)["met"]


def test_long_session():
    offsets = long_session_offsets()
    assert offsets[0] == 600 and LIFETIME_S - 60 in offsets and LIFETIME_S + 60 in offsets and max(offsets) <= 13 * 3600
    assert all(b - a < IDLE_S for a, b in zip(offsets, offsets[1:]))
    lines = [{"elapsed_s": o, "status": 200 if o < LIFETIME_S else 401} for o in offsets if o <= LIFETIME_S + 60]
    d = decide_long_session(lines)
    assert d["met"] and d["first_refusal_elapsed_s"] == LIFETIME_S + 60
    # Refused early, never refused, accepted late, or a 429 in between (left out).
    assert not decide_long_session([dict(l, status=401) if l["elapsed_s"] == 3000 else l for l in lines])["met"]
    assert not decide_long_session([dict(l, status=200) for l in lines])["met"]
    assert decide_long_session([dict(l, status=429) if l["elapsed_s"] == 3000 else l for l in lines])["met"]
    assert not decide_long_session([l for l in lines if not 600 <= l["elapsed_s"] <= 3000])["met"]


def test_tokens_found():
    assert tokens_found(["a xyz b", "c"], ["xyz", "nope"]) == 1
    assert tokens_found([], ["x"]) == 0


def test_the_client_keeps_no_cookie_between_requests(tmp_path):
    import httpx
    from evaluation.verification.v08_auth import Client, Log, Pacer

    sent = []

    def answer(request):
        sent.append(request.headers.get("cookie"))
        return httpx.Response(200, headers={"set-cookie": "__Host-wiki_session=abc; Path=/; Secure; HttpOnly"})

    client = Client(False, Log(tmp_path / "log.jsonl"), Pacer(0))
    client._http._transport = httpx.MockTransport(answer)
    client.request("GET", "/auth/me")
    client.request("GET", "/auth/me")
    client.request("GET", "/auth/me", token="mine")
    assert sent == [None, None, "__Host-wiki_session=mine"]


def test_the_link_found_is_one_emailed_after_the_tokens_taken_before(monkeypatch):
    import httpx
    from evaluation.verification import v08_auth

    messages = [{"ID": "1", "Text": "https://localhost/unlock?token=OLD1", "To": [{"Address": "a@x"}]}]

    def answer(request):
        if request.url.path == "/api/v1/search":
            return httpx.Response(200, json={"messages": [{"ID": m["ID"]} for m in messages]})
        return httpx.Response(200, json=next(m for m in messages if m["ID"] == request.url.path.rsplit("/", 1)[1]))

    monkeypatch.setattr(v08_auth.time, "sleep", lambda s: messages.append(
        {"ID": "2", "Text": "https://localhost/unlock?token=NEW2", "To": [{"Address": "a@x"}]}))
    mail = v08_auth.Mail("http://mail")
    mail._http = httpx.Client(base_url="http://mail", transport=httpx.MockTransport(answer))
    seen = mail.tokens("a@x", "unlock")
    assert seen == {"OLD1"}
    assert mail.link("a@x", "unlock", seen=seen) == ("NEW2", ["a@x"])
