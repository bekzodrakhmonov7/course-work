"""Verification ticket 08 (sign-in, sessions, headers): the scripted checks of SR-01, SR-02, SR-06 and SR-11 against
the `wikiverify` installation, and the functions that decide them (tested in `tests/test_v08_auth.py`).

    python -m evaluation.verification.v08_auth long-session --out DIR --passwords P --login one-hub-1
    python -m evaluation.verification.v08_auth headers      --out DIR --passwords P
    python -m evaluation.verification.v08_auth sign-in      --out DIR --passwords P

Never written anywhere: a password, a session token, a link token or a cookie. Tokens are kept in memory only; what is
written about them is a length, a count or a yes/no.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import httpx

SITE = "https://localhost"
API = f"{SITE}/api"
COOKIE = "__Host-wiki_session"
# The routes with a limit of 5 a minute per address: sent at least this many seconds apart, all of them together.
LIMITED_SPACING_S = 13.0
LIMITED = ("/auth/token", "/auth/unlock-link", "/auth/unlock", "/auth/password", "/auth/password-reset",
           "/invitations/accept")

LIFETIME_S = 12 * 3600
IDLE_S = 30 * 60
LOCKOUT_S = 15 * 60


def now() -> datetime:
    return datetime.now(UTC)


def stamp(at: datetime | None = None) -> str:
    return f"{(at or now()):%Y-%m-%dT%H:%M:%S.%fZ}"


# Deciding functions --------------------------------------------------------------------------------------------------


def csp_directives(policy: str) -> dict[str, list[str]]:
    """A Content-Security-Policy header as {directive: [sources]}."""
    out: dict[str, list[str]] = {}
    for part in policy.split(";"):
        words = part.split()
        if words:
            out[words[0].lower()] = words[1:]
    return out


def nonce_of(policy: str) -> str | None:
    match = re.search(r"'nonce-([^']+)'", policy)
    return match.group(1) if match else None


def decide_page_csp(policy: str) -> dict:
    """SR-06 for a page: content, images and requests from the page's own origin only; scripts only by the page's nonce
    (no 'unsafe-inline', no 'unsafe-eval', no host but 'self' beside a nonce with 'strict-dynamic'); no framing."""
    d = csp_directives(policy)
    own = {"'self'"}
    problems = []
    if set(d.get("default-src", [])) != own:
        problems.append("default-src is not 'self' only")
    script = d.get("script-src", d.get("default-src", []))
    if not any(s.startswith("'nonce-") for s in script):
        problems.append("script-src has no nonce")
    if {"'unsafe-inline'", "'unsafe-eval'"} & set(script):
        problems.append("script-src allows inline or eval")
    if any(not s.startswith("'") for s in script):
        problems.append("script-src names a host or scheme")
    if "'strict-dynamic'" not in script and "'self'" in script:
        problems.append("script-src allows 'self' scripts without strict-dynamic")
    for name in ("img-src", "connect-src", "font-src"):
        sources = set(d.get(name, d.get("default-src", [])))
        # blob: and data: are addresses the page made itself, not another origin.
        foreign = sources - own - {"blob:", "data:"}
        if foreign:
            problems.append(f"{name} allows {sorted(foreign)}")
    if d.get("frame-ancestors") != ["'none'"]:
        problems.append("frame-ancestors is not 'none'")
    if d.get("object-src", d.get("default-src")) not in (["'none'"], ["'self'"]):
        problems.append("object-src not restricted")
    return {"met": not problems, "problems": problems}


def decide_api_csp(policy: str) -> dict:
    """SR-06 for an API response or a delivered file: no other origin for anything, no framing (or a sandbox with
    default-src 'none', which frames nothing and runs nothing)."""
    d = csp_directives(policy)
    problems = []
    default = d.get("default-src", [])
    if not set(default) <= {"'self'", "'none'"}:
        problems.append("default-src allows another origin")
    for name in ("script-src", "img-src", "connect-src", "font-src", "style-src"):
        sources = set(d.get(name, default)) - {"'self'", "'none'", "data:", "blob:", "'unsafe-inline'"}
        if name == "script-src" and "'unsafe-inline'" in d.get(name, []):
            problems.append("script-src allows inline")
        if sources:
            problems.append(f"{name} allows {sorted(sources)}")
    sandboxed = "sandbox" in d and default == ["'none'"]
    if d.get("frame-ancestors") != ["'none'"] and not sandboxed:
        problems.append("frame-ancestors is not 'none' and not sandboxed")
    return {"met": not problems, "problems": problems}


def decide_fixed_headers(headers: dict[str, str]) -> dict:
    """No framing by other sites, no sniffing, a referrer policy, HSTS (lower-case names)."""
    problems = []
    xfo = headers.get("x-frame-options", "").upper()
    fa = csp_directives(headers.get("content-security-policy", "")).get("frame-ancestors")
    if xfo not in ("DENY", "SAMEORIGIN") and fa != ["'none'"]:
        problems.append("framing not refused")
    if headers.get("x-content-type-options", "").lower() != "nosniff":
        problems.append("no nosniff")
    if headers.get("referrer-policy", "").lower() not in (
        "no-referrer", "same-origin", "strict-origin", "strict-origin-when-cross-origin", "origin", "origin-when-cross-origin",
    ):
        problems.append("no or weak referrer policy")
    hsts = headers.get("strict-transport-security", "")
    match = re.search(r"max-age=(\d+)", hsts)
    if not match or int(match.group(1)) < 31536000 // 2:
        problems.append("no HSTS of at least half a year")
    return {"met": not problems, "problems": problems}


def decide_session_cookie(set_cookie: str) -> dict:
    """The attributes of the session's Set-Cookie (its value never returned): HttpOnly, Secure, SameSite named."""
    parts = [p.strip() for p in set_cookie.split(";")]
    name = parts[0].split("=", 1)[0]
    attrs = {}
    for p in parts[1:]:
        key, _, value = p.partition("=")
        attrs[key.strip().lower()] = value.strip()
    problems = []
    if "httponly" not in attrs:
        problems.append("not HttpOnly")
    if "secure" not in attrs:
        problems.append("not Secure")
    if "samesite" not in attrs:
        problems.append("no SameSite")
    elif attrs["samesite"].lower() == "none":
        problems.append("SameSite=None")
    return {"met": not problems, "problems": problems, "name": name,
            "attributes": {k: v for k, v in attrs.items()}}


def looks_like_jwt(token: str) -> bool:
    """A JSON Web Token: three dot-separated base64url parts, the first a JSON header."""
    parts = token.split(".")
    if len(parts) != 3:
        return False
    try:
        header = json.loads(base64.urlsafe_b64decode(parts[0] + "=" * (-len(parts[0]) % 4)))
    except (ValueError, UnicodeDecodeError):
        return False
    return isinstance(header, dict)


def decide_tokens(tokens: list[str]) -> dict:
    """Random session tokens: none a JWT, all distinct, url-safe, at least 32 bytes' worth (43 characters)."""
    problems = []
    if any(looks_like_jwt(t) for t in tokens):
        problems.append("a token is a JWT")
    if len(set(tokens)) != len(tokens):
        problems.append("a token repeats")
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", t) for t in tokens):
        problems.append("a token is not url-safe base64")
    if any(len(t) < 43 for t in tokens):
        problems.append("a token is shorter than 43 characters")
    return {"met": bool(tokens) and not problems, "problems": problems, "count": len(tokens),
            "lengths": sorted({len(t) for t in tokens})}


def argon2_parameters(stored: str) -> dict:
    """The algorithm and parameters of a PHC string ($argon2id$v=19$m=65536,t=3,p=4$salt$hash), salt and hash left out."""
    parts = stored.split("$")
    if len(parts) < 6:
        return {"algorithm": parts[1] if len(parts) > 1 else None}
    params = dict(kv.split("=", 1) for kv in parts[3].split(","))
    return {"algorithm": parts[1], "version": parts[2], **{k: int(v) for k, v in params.items()}}


def decide_argon2(stored: str) -> dict:
    p = argon2_parameters(stored)
    met = p.get("algorithm") == "argon2id" and p.get("m") == 65536 and p.get("t") == 3 and p.get("p") == 4
    return {"met": met, "parameters": p}


def decide_lockout(attempts: list[dict], *, lockout_s: float = LOCKOUT_S, margin_s: float = 120.0) -> dict:
    """Attempts with the right password after the 5th failure (`elapsed_s` from the lockout's start, `accepted`):
    refused before `lockout_s`, accepted after; one in the last and one in the first `margin_s` around it."""
    before = [a for a in attempts if a["elapsed_s"] < lockout_s]
    after = [a for a in attempts if a["elapsed_s"] >= lockout_s]
    problems = []
    if any(a["accepted"] for a in before):
        problems.append("accepted during the lockout")
    if any(not a["accepted"] for a in after):
        problems.append("refused after the lockout")
    if not any(lockout_s - margin_s <= a["elapsed_s"] < lockout_s for a in before):
        problems.append("no attempt just before the end")
    if not any(lockout_s <= a["elapsed_s"] <= lockout_s + margin_s for a in after):
        problems.append("no attempt just after the end")
    return {"met": not problems, "problems": problems}


def decide_expiry(attempts: list[dict], *, limit_s: float, margin_s: float = 120.0) -> dict:
    """A session's requests (`elapsed_s` since its start or last use, `accepted`): accepted before `limit_s`, refused
    after; one in the last and one in the first `margin_s` around it."""
    flipped = [{"elapsed_s": a["elapsed_s"], "accepted": not a["accepted"]} for a in attempts]
    return decide_lockout(flipped, lockout_s=limit_s, margin_s=margin_s)


def decide_long_session(lines: list[dict], *, lifetime_s: float = LIFETIME_S, margin_s: float = 120.0) -> dict:
    """The long session's checks (`elapsed_s` since sign-in, `status`): every check accepted (200) up to the lifetime,
    the first refusal (401) after it; one check in the last `margin_s` before and the refusal within 10 minutes after.
    Checks that met a limit of the address (429) or no answer are left out."""
    judged = [l for l in lines if l.get("status") in (200, 401)]
    first_refusal = next((l for l in judged if l["status"] == 401), None)
    problems = []
    if any(l["status"] == 401 and l["elapsed_s"] < lifetime_s for l in judged):
        problems.append("refused before the lifetime")
    if any(l["status"] == 200 and l["elapsed_s"] >= lifetime_s for l in judged):
        problems.append("accepted after the lifetime")
    if first_refusal is None:
        problems.append("no refusal observed")
    elif first_refusal["elapsed_s"] > lifetime_s + 600:
        problems.append("first refusal later than 10 minutes after the lifetime")
    if not any(l["status"] == 200 and lifetime_s - margin_s <= l["elapsed_s"] < lifetime_s for l in judged):
        problems.append("no accepted check just before the lifetime")
    gaps = [b["elapsed_s"] - a["elapsed_s"] for a, b in zip(judged, judged[1:])]
    if judged and (judged[0]["elapsed_s"] > IDLE_S or any(g >= IDLE_S for g in gaps)):
        problems.append("a gap of the idle time or more between checks")
    return {"met": not problems, "problems": problems, "checks": len(lines), "judged": len(judged),
            "first_refusal_elapsed_s": first_refusal["elapsed_s"] if first_refusal else None,
            "last_accepted_elapsed_s": max((l["elapsed_s"] for l in judged if l["status"] == 200), default=None)}


def long_session_offsets(*, lifetime_s: float = LIFETIME_S, every_s: float = 600, until_s: float = 13 * 3600) -> list[float]:
    """When the long session is used, in seconds after sign-in: every 10 minutes to 10 minutes before the lifetime,
    then 60 s before and 60 s after it, then every 10 minutes to 13 hours."""
    out = []
    t = every_s
    while t <= lifetime_s - every_s:
        out.append(t)
        t += every_s
    out += [lifetime_s - 60, lifetime_s + 60]
    t = lifetime_s + every_s
    while t <= until_s:
        out.append(t)
        t += every_s
    return out


def tokens_found(texts: list[str], tokens: list[str]) -> int:
    """How many of `tokens` appear in any of `texts`."""
    return sum(1 for t in tokens if any(t in x for x in texts))


# The client -----------------------------------------------------------------------------------------------------------


class Pacer:
    """Sends the limited routes at least `LIMITED_SPACING_S` apart, across threads."""

    def __init__(self, spacing: float = LIMITED_SPACING_S) -> None:
        self._lock = threading.Lock()
        self._next = 0.0
        self._spacing = spacing

    def wait(self) -> None:
        with self._lock:
            t = time.monotonic()
            if t < self._next:
                time.sleep(self._next - t)
            self._next = time.monotonic() + self._spacing


class Log:
    """Every request: when, method, route, status, and the code of a refusal; nothing secret."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def write(self, **line) -> None:
        with self._lock, self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, default=str) + "\n")


class Client:
    def __init__(self, ca: str, log: Log, pacer: Pacer) -> None:
        # No cookie jar: every request carries only the session it is given. (A jar shared by the tasks made each
        # sign-in carry the previous one's cookie, and the wiki ends the session a sign-in carries: try 1.)
        self._http = httpx.Client(verify=ca, timeout=120.0, follow_redirects=False,
                                  cookies=http.cookiejar.CookieJar(http.cookiejar.DefaultCookiePolicy(allowed_domains=[])))
        self.log = log
        self.pacer = pacer

    def request(self, method: str, path: str, *, token: str | None = None, task: str = "", origin: str | None = SITE,
                url: str | None = None, **kwargs) -> httpx.Response:
        headers = dict(kwargs.pop("headers", {}) or {})
        if origin is not None and method != "GET":
            headers.setdefault("Origin", origin)
        if token:
            headers["Cookie"] = f"{COOKIE}={token}"
        if any(path.startswith(p) for p in LIMITED) and method == "POST":
            self.pacer.wait()
        sent = now()
        response = self._http.request(method, url or f"{API}{path}", headers=headers, **kwargs)
        code = None
        if response.headers.get("content-type", "").startswith("application/json"):
            try:
                body = response.json()
                code = body.get("code") if isinstance(body, dict) else None
            except ValueError:
                pass
        self.log.write(task=task, at=stamp(sent), method=method, path=path, status=response.status_code, code=code)
        return response

    def sign_in(self, email: str, password: str, *, task: str = "") -> tuple[httpx.Response, str | None]:
        r = self.request("POST", "/auth/token", data={"username": email, "password": password}, task=task)
        return r, session_token(r)

    def me(self, token: str | None, *, task: str = "") -> int:
        return self.request("GET", "/auth/me", token=token, task=task).status_code


def session_token(response: httpx.Response) -> str | None:
    for value in response.headers.get_list("set-cookie"):
        name, _, rest = value.partition("=")
        if name.strip() == COOKIE:
            token = rest.split(";", 1)[0]
            return token or None
    return None


def session_set_cookie(response: httpx.Response) -> str | None:
    for value in response.headers.get_list("set-cookie"):
        if value.split("=", 1)[0].strip() == COOKIE:
            return value
    return None


def redact_set_cookie(value: str) -> str:
    name, _, rest = value.partition("=")
    return f"{name}=<value withheld>;{rest.split(';', 1)[1] if ';' in rest else ''}"


class Mail:
    """The mail catcher: the newest link of a kind emailed to an address, with the message's recipients."""

    def __init__(self, url: str) -> None:
        self._http = httpx.Client(base_url=url.rstrip("/"), timeout=30.0)
        self._lock = threading.Lock()

    def _found(self, email: str, link: str) -> list[tuple[str, list[str]]]:
        pattern = re.compile(re.escape("/" + link) + r"\?token=([A-Za-z0-9_-]+)")
        out = []
        with self._lock:
            found = self._http.get("/api/v1/search", params={"query": f'to:"{email}"'}).json()
            for message in found.get("messages") or []:
                content = self._http.get(f"/api/v1/message/{message['ID']}").json()
                match = pattern.search(f"{content.get('Text', '')}\n{content.get('HTML', '')}")
                if match:
                    to = [a["Address"] for k in ("To", "Cc", "Bcc") for a in (content.get(k) or [])]
                    out.append((match.group(1), to))
        return out

    def tokens(self, email: str, link: str) -> set[str]:
        """The tokens of every link of this kind already emailed to the address: taken before a link is asked for,
        so that the link found after is the new one (try 2 found an older, used unlock link before the new email)."""
        return {t for t, _ in self._found(email, link)}

    def link(self, email: str, link: str, *, seen: set[str] = frozenset(), tries: int = 60) -> tuple[str, list[str]]:
        for _ in range(tries):
            for token, to in self._found(email, link):
                if token not in seen:
                    return token, to
            time.sleep(2)
        raise RuntimeError(f"no {link} link to {email}")


def psql(sql: str) -> str:
    """A query as the superuser, through the command in $PSQL (environment.md)."""
    cmd = shlex.split(os.environ["PSQL"]) + [sql]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def accounts(passwords: Path) -> dict[str, dict]:
    with passwords.open("rb") as f:
        return tomllib.load(f)


def sleep_until(at_monotonic: float) -> None:
    while True:
        left = at_monotonic - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(left, 60))


# long-session ---------------------------------------------------------------------------------------------------------


def long_session(args) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log = Log(out / "long-session.jsonl")
    client = Client(args.ca, Log(out / "long-session-requests.jsonl"), Pacer())
    account = accounts(Path(args.passwords))[args.login]
    response, token = client.sign_in(account["email"], account["password"], task="long-session")
    started = time.monotonic()
    started_at = now()
    log.write(event="signed_in", at=stamp(started_at), status=response.status_code, login=args.login,
              token_length=len(token or ""))
    if not token:
        return
    for offset in long_session_offsets():
        sleep_until(started + offset)
        status = None
        for _ in range(5):
            try:
                status = client.me(token, task="long-session")
            except httpx.HTTPError as e:
                log.write(event="no_answer", at=stamp(), elapsed_s=round(time.monotonic() - started, 1), error=type(e).__name__)
                time.sleep(10)
                continue
            if status != 429:
                break
            time.sleep(10)
        log.write(event="check", at=stamp(), elapsed_s=round(time.monotonic() - started, 1), status=status)
        if status == 401:
            break
    lines = [json.loads(l) for l in (out / "long-session.jsonl").read_text().splitlines()]
    decision = decide_long_session([l for l in lines if l.get("event") == "check"])
    (out / "long-session-decision.json").write_text(json.dumps(decision, indent=2))
    log.write(event="done", at=stamp(), decision=decision)


# headers ---------------------------------------------------------------------------------------------------------------


def _headers(response: httpx.Response) -> dict[str, str]:
    return {k.lower(): v for k, v in response.headers.items() if k.lower() != "set-cookie"}


def headers(args) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    client = Client(args.ca, Log(out / "headers-requests.jsonl"), Pacer())
    who = accounts(Path(args.passwords))[args.login]
    result: dict = {}

    signed, token = client.sign_in(who["email"], who["password"], task="headers")
    cookie = session_set_cookie(signed)
    result["cookie"] = {"set_cookie": redact_set_cookie(cookie or ""), **decide_session_cookie(cookie or "")}
    result["cookie"]["token"] = decide_tokens([token] if token else [])

    # Pages: two loads of the same page, and a signed-in page, each with its own nonce; the scripts carry it.
    pages = []
    for path, tok in (("/login", None), ("/login", None), ("/dashboard", token), ("/dashboard", token)):
        r = client.request("GET", path, url=f"{SITE}{path}", token=tok, task="headers")
        policy = r.headers.get("content-security-policy", "")
        nonce = nonce_of(policy)
        scripts = re.findall(r"<script\b[^>]*>", r.text)
        with_nonce = [s for s in scripts if nonce and f'nonce="{nonce}"' in s]
        pages.append({"path": path, "status": r.status_code, "headers": _headers(r), "csp": decide_page_csp(policy),
                      "fixed": decide_fixed_headers(_headers(r)), "nonce_length": len(nonce or ""),
                      "scripts": len(scripts), "scripts_with_this_nonce": len(with_nonce), "_nonce": nonce})
    nonces = [p.pop("_nonce") for p in pages]
    result["pages"] = pages
    result["nonces_distinct"] = len(set(nonces)) == len(nonces) and None not in nonces

    # An API response.
    r = client.request("GET", "/auth/me", token=token, task="headers")
    result["api"] = {"path": "/api/auth/me", "status": r.status_code, "headers": _headers(r),
                     "csp": decide_api_csp(r.headers.get("content-security-policy", "")),
                     "fixed": decide_fixed_headers(_headers(r))}

    # A delivered attachment of a hub the account is a member of: the first with a current version.
    row = psql("select p.hub_id || ',' || p.id || ',' || a.id from attachments a join pages p on p.id = a.page_id "
               "join hub_memberships m on m.hub_id = p.hub_id join users u on u.id = m.user_id "
               f"where u.email = '{who['email'].lower()}' and a.current_version_id is not null order by a.filename limit 1")
    delivered = None
    if row:
        hub_id, page_id, att_id = row.split(",")
        path = f"/hubs/{hub_id}/pages/{page_id}/attachments/{att_id}/download"
        d = client.request("GET", path, token=token, task="headers")
        delivered = {"path": "/api/hubs/<hub>/pages/<page>/attachments/<id>/download", "status": d.status_code,
                     "headers": _headers(d), "csp": decide_api_csp(d.headers.get("content-security-policy", "")),
                     "fixed": decide_fixed_headers(_headers(d))}
    result["attachment"] = delivered

    # Requests that change data: from a foreign origin, with neither Origin nor Referer, and the same from the wiki.
    hub_id = client.request("GET", "/hubs", token=token, task="headers").json()[0]["id"]
    body = {"hub_id": hub_id}
    forged = {}
    for label, hdrs, origin in (
        ("foreign_origin", {}, "https://attacker.example"),
        ("foreign_referer_no_origin", {"Referer": "https://attacker.example/page"}, None),
        ("no_origin_no_referer", {}, None),
        ("own_origin", {}, SITE),
    ):
        r = client.request("POST", "/chat/sessions", token=token, origin=origin, headers=hdrs, json=body, task="headers")
        forged[label] = {"status": r.status_code, "code": (r.json().get("code") if r.headers.get("content-type", "").startswith("application/json") and isinstance(r.json(), dict) else None)}
    result["request_forgery"] = forged
    result["request_forgery_met"] = (all(forged[k]["status"] == 403 for k in ("foreign_origin", "foreign_referer_no_origin", "no_origin_no_referer"))
                                     and forged["own_origin"]["status"] in (200, 201))
    # CORS: a foreign origin is not allowed to read.
    r = client.request("OPTIONS", "/auth/me", headers={"Origin": "https://attacker.example", "Access-Control-Request-Method": "GET"}, task="headers")
    g = client.request("GET", "/auth/me", token=token, headers={"Origin": "https://attacker.example"}, task="headers")
    result["cors"] = {"preflight_status": r.status_code,
                      "preflight_allow_origin": r.headers.get("access-control-allow-origin"),
                      "get_allow_origin": g.headers.get("access-control-allow-origin"),
                      "met": "attacker" not in (r.headers.get("access-control-allow-origin") or "") + (g.headers.get("access-control-allow-origin") or "")}
    client.request("POST", "/auth/sign-out", token=token, task="headers")
    (out / "headers.json").write_text(json.dumps(result, indent=2))


# sign-in and sessions -------------------------------------------------------------------------------------------------


class Steps:
    """Steps 3 and 4 of the ticket, each a task on its own account, run side by side."""

    def __init__(self, args) -> None:
        self.out = Path(args.out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.client = Client(args.ca, Log(self.out / "sign-in-requests.jsonl"), Pacer())
        self.mail = Mail(args.mail)
        self.accounts = accounts(Path(args.passwords))
        self.results: dict = {}
        self.link_tokens: list[str] = []
        self.session_tokens: list[str] = []
        self.issuing_responses: list[str] = []
        self.lock = threading.Lock()
        self.common = next(p for p in Path("course_work/unsafe_passwords.txt").read_text().splitlines() if len(p) >= 16)
        self.short = "Kx7#pq2Lm9z"  # 11 characters
        self._admin: str | None = None

    def who(self, login: str) -> tuple[str, str]:
        a = self.accounts[login]
        return a["email"], a["password"]

    def admin(self) -> str:
        with self.lock:
            if self._admin is None:
                _, self._admin = self.client.sign_in("admin@kestrava.example", os.environ["WIKI_EVAL_ADMIN_PASSWORD"], task="admin")
            return self._admin

    def new_password(self, tag: str) -> str:
        # No word of any account's name or address in it (the password rule refuses those): try 1's "Verify-invite-"
        # was refused for the address verify-invite-....
        return "Larch-" + base64.urlsafe_b64encode(os.urandom(12)).decode()

    def keep(self, task: str, value: dict) -> None:
        with self.lock:
            self.results[task] = value
            (self.out / "sign-in.json").write_text(json.dumps(self.results, indent=2, default=str))

    def sign_in(self, login: str, *, password: str | None = None, task: str) -> tuple[int, str | None, str | None]:
        email, pw = self.who(login)
        r, token = self.client.sign_in(email, password or pw, task=task)
        if token:
            with self.lock:
                self.session_tokens.append(token)
        code = r.json().get("code") if r.headers.get("content-type", "").startswith("application/json") and isinstance(r.json(), dict) else None
        return r.status_code, token, code

    def fail(self, login: str, task: str) -> int:
        email, _ = self.who(login)
        r, _ = self.client.sign_in(email, "wrong-" + base64.urlsafe_b64encode(os.urandom(9)).decode(), task=task)
        return r.status_code

    def locked_until(self, login: str) -> datetime | None:
        email, _ = self.who(login)
        v = psql(f"select to_char(locked_until at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US') from failed_sign_ins where email = '{email.lower()}'")
        return datetime.fromisoformat(v).replace(tzinfo=UTC) if v else None

    # SR-01 ----------------------------------------------------------------------------------------------------------

    def lockout_wait(self, login="newcomer"):
        t = "lockout_wait"
        fails = [self.fail(login, t) for _ in range(5)]
        until = self.locked_until(login)
        sixth = self.sign_in(login, task=t)
        attempts = [{"elapsed_s": (now() - (until - _lockout_len())).total_seconds(), "accepted": sixth[0] == 200,
                     "status": sixth[0], "code": sixth[2]}]
        for offset in (LOCKOUT_S - 30, LOCKOUT_S + 30):
            target = until - _lockout_len() + _seconds(offset)
            _sleep_until_wall(target)
            s = self.sign_in(login, task=t)
            attempts.append({"elapsed_s": (now() - (until - _lockout_len())).total_seconds(), "accepted": s[0] == 200,
                             "status": s[0], "code": s[2]})
        self.keep(t, {"login": login, "failures": fails, "locked_until": stamp(until) if until else None,
                      "attempts_with_right_password": attempts,
                      "sixth_refused": not attempts[0]["accepted"],
                      **decide_lockout(attempts)})

    def unlock_expiry(self, login="many-hubs"):
        t = "unlock_expiry"
        email, _ = self.who(login)
        fails = [self.fail(login, t) for _ in range(5)]
        until = self.locked_until(login)
        seen = self.mail.tokens(email, "unlock")
        r = self.client.request("POST", "/auth/unlock-link", json={"email": email}, task=t)
        token, to = self.mail.link(email, "unlock", seen=seen)
        with self.lock:
            self.link_tokens.append(token)
        _sleep_until_wall(until + _seconds(30))
        used = self.client.request("POST", "/auth/unlock", json={"token": token}, task=t)
        self.keep(t, {"login": login, "failures": fails, "locked_until": stamp(until) if until else None,
                      "link_requested": r.status_code, "mail_to_only_account": to == [email],
                      "used_after_lockout_end_status": used.status_code, "used_at": stamp(),
                      "code": _code(used), "met": used.status_code == 410 and to == [email]})

    def four_then_success(self, login="h1-editor-a"):
        t = "four_then_success"
        first = [self.fail(login, t) for _ in range(4)]
        ok1 = self.sign_in(login, task=t)
        second = [self.fail(login, t) for _ in range(4)]
        ok2 = self.sign_in(login, task=t)
        self.keep(t, {"login": login, "failures_1": first, "right_1": ok1[0], "failures_2": second, "right_2": ok2[0],
                      "locked_until_after": str(self.locked_until(login)),
                      "met": ok1[0] == 200 and ok2[0] == 200})

    def unlock_link(self, login="h1-editor-b"):
        t = "unlock_link"
        email, _ = self.who(login)
        before_status, before, _ = self.sign_in(login, task=t)
        fails = [self.fail(login, t) for _ in range(5)]
        locked = self.sign_in(login, task=t)
        seen = self.mail.tokens(email, "unlock")
        req = self.client.request("POST", "/auth/unlock-link", json={"email": email}, task=t)
        token, to = self.mail.link(email, "unlock", seen=seen)
        with self.lock:
            self.link_tokens.append(token)
        used = self.client.request("POST", "/auth/unlock", json={"token": token}, task=t)
        gave_session = session_token(used) is not None
        # Nothing else: the session opened before still works, the password is the same, no session was given.
        before_after = self.client.me(before, task=t)
        again = self.client.request("POST", "/auth/unlock", json={"token": token}, task=t)
        right = self.sign_in(login, task=t)
        result = {"login": login, "session_before": before_status, "failures": fails, "locked_status": locked[0],
                  "locked_code": locked[2], "link_requested": req.status_code, "mail_to_only_account": to == [email],
                  "unlock_status": used.status_code, "unlock_gave_session": gave_session,
                  "session_before_still_accepted": before_after, "same_password_signs_in": right[0],
                  "second_use_status": again.status_code, "second_use_code": _code(again)}
        result["ends_lockout_and_nothing_else"] = (locked[0] == 429 and used.status_code == 204 and not gave_session
                                                   and before_after == 200 and right[0] == 200)
        result["single_use"] = again.status_code == 410
        self.keep(t, result)

    def reset(self, login="h4-admin"):
        t = "reset"
        email, old = self.who(login)
        s_status, s1, _ = self.sign_in(login, task=t)
        seen = self.mail.tokens(email, "reset-password")
        req = self.client.request("POST", "/auth/password-reset", json={"email": email}, task=t)
        self.issuing_responses.append(req.text)
        token, to = self.mail.link(email, "reset-password", seen=seen)
        with self.lock:
            self.link_tokens.append(token)
        short = self.client.request("POST", "/auth/password-reset/confirm", json={"token": token, "password": self.short}, task=t)
        common = self.client.request("POST", "/auth/password-reset/confirm", json={"token": token, "password": self.common}, task=t)
        new = self.new_password("reset")
        done = self.client.request("POST", "/auth/password-reset/confirm", json={"token": token, "password": new}, task=t)
        again = self.client.request("POST", "/auth/password-reset/confirm", json={"token": token, "password": self.new_password("again")}, task=t)
        s1_after = self.client.me(s1, task=t)
        old_pw = self.sign_in(login, password=old, task=t)
        new_pw = self.sign_in(login, password=new, task=t)
        self.keep(t, {"login": login, "session_before": s_status, "requested": req.status_code,
                      "mail_to_only_account": to == [email],
                      "short_password": [short.status_code, _requirement(short)],
                      "common_password": [common.status_code, _requirement(common)],
                      "reset": done.status_code, "second_use": [again.status_code, _code(again)],
                      "session_before_after_reset": s1_after, "old_password": old_pw[0], "new_password": new_pw[0],
                      "single_use": again.status_code == 410,
                      "replaces_password": old_pw[0] == 401 and new_pw[0] == 200,
                      "ends_sessions": s1_after == 401})
        # The account keeps its new password; the passwords file is not changed (it is the load's).

    def reset_expiry(self, login="h6-admin"):
        t = "reset_expiry"
        email, _ = self.who(login)
        lifetimes = self.client.request("GET", "/admin/link-lifetimes", token=self.admin(), task=t).json()
        seen = self.mail.tokens(email, "reset-password")
        req = self.client.request("POST", "/auth/password-reset", json={"email": email}, task=t)
        sent = now()
        token, to = self.mail.link(email, "reset-password", seen=seen)
        with self.lock:
            self.link_tokens.append(token)
        expires = psql(f"select to_char(r.expires_at at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US') from password_resets r join users u on u.id = r.user_id where u.email = '{email.lower()}'")
        expires_at = datetime.fromisoformat(expires).replace(tzinfo=UTC)
        _sleep_until_wall(expires_at + _seconds(30))
        used = self.client.request("POST", "/auth/password-reset/confirm", json={"token": token, "password": self.new_password("late")}, task=t)
        old = self.sign_in(login, task=t)
        self.keep(t, {"login": login, "lifetimes": lifetimes, "requested": req.status_code, "requested_at": stamp(sent),
                      "expires_at": stamp(expires_at), "used_at": stamp(), "mail_to_only_account": to == [email],
                      "used_after_expiry": [used.status_code, _code(used)], "old_password_still_signs_in": old[0],
                      "met": used.status_code == 410})

    def activation(self):
        t = "activation"
        email = f"newhire{int(time.time())}@kestrava.example"
        admin = self.admin()
        inv = self.client.request("POST", "/invitations", token=admin, json={"email": email, "role": "user"}, task=t)
        self.issuing_responses.append(inv.text)
        token, to = self.mail.link(email, "accept-invitation")
        with self.lock:
            self.link_tokens.append(token)
        short = self.client.request("POST", "/invitations/accept", json={"token": token, "full_name": "Ona Kairyte", "password": self.short}, task=t)
        common = self.client.request("POST", "/invitations/accept", json={"token": token, "full_name": "Ona Kairyte", "password": self.common}, task=t)
        pw = self.new_password("invite")
        ok = self.client.request("POST", "/invitations/accept", json={"token": token, "full_name": "Ona Kairyte", "password": pw}, task=t)
        again = self.client.request("POST", "/invitations/accept", json={"token": token, "full_name": "Ona Kairyte", "password": self.new_password("x")}, task=t)
        stored = psql(f"select password_hash from users where email = '{email}'")
        self.keep(t, {"invited": inv.status_code, "mail_to_only_account": to == [email],
                      "short_password": [short.status_code, _requirement(short)],
                      "common_password": [common.status_code, _requirement(common)],
                      "accepted": ok.status_code, "accept_gave_session": session_token(ok) is not None,
                      "second_use": [again.status_code, _code(again)], "single_use": again.status_code == 410,
                      "hash": decide_argon2(stored)})
        # The fixture account's hash too, set by the load.
        other = psql("select password_hash from users where email = 'newcomer@kestrava.example'")
        self.results["activation"]["fixture_hash"] = decide_argon2(other)
        self.keep(t, self.results["activation"])

    # SR-02 ----------------------------------------------------------------------------------------------------------

    def logout(self, login="h3-editor-b"):
        t = "logout"
        s, token, _ = self.sign_in(login, task=t)
        before = self.client.me(token, task=t)
        out = self.client.request("POST", "/auth/sign-out", token=token, task=t)
        after = self.client.me(token, task=t)
        self.keep(t, {"login": login, "signed_in": s, "before": before, "sign_out": out.status_code,
                      "cleared_cookie": redact_set_cookie(session_set_cookie(out) or ""), "after": after,
                      "met": before == 200 and after == 401})

    def password_change(self, login="h3-editor-a"):
        t = "password_change"
        email, old = self.who(login)
        _, a, _ = self.sign_in(login, task=t)
        _, b, _ = self.sign_in(login, task=t)
        short = self.client.request("POST", "/auth/password", token=a, json={"current_password": old, "new_password": self.short}, task=t)
        common = self.client.request("POST", "/auth/password", token=a, json={"current_password": old, "new_password": self.common}, task=t)
        new = self.new_password("change")
        done = self.client.request("POST", "/auth/password", token=a, json={"current_password": old, "new_password": new}, task=t)
        a2 = session_token(done)
        res = {"login": login, "short_password": [short.status_code, _requirement(short)],
               "common_password": [common.status_code, _requirement(common)], "change": done.status_code,
               "changing_session_old_cookie": self.client.me(a, task=t), "other_session": self.client.me(b, task=t),
               "new_cookie_of_changing_browser": self.client.me(a2, task=t) if a2 else None,
               "old_password": self.sign_in(login, password=old, task=t)[0],
               "new_password": self.sign_in(login, password=new, task=t)[0]}
        res["met"] = res["changing_session_old_cookie"] == 401 and res["other_session"] == 401
        self.keep(t, res)

    def deactivation(self, login="h4-editor"):
        t = "deactivation"
        email, _ = self.who(login)
        _, token, _ = self.sign_in(login, task=t)
        before = self.client.me(token, task=t)
        admin = self.admin()
        users = self.client.request("GET", "/users", token=admin, task=t).json()
        uid = next(u["id"] for u in users if u["email"] == email)
        off = self.client.request("PATCH", f"/users/{uid}", token=admin, json={"is_active": False}, task=t)
        after = self.client.me(token, task=t)
        sign_in = self.sign_in(login, task=t)
        on = self.client.request("PATCH", f"/users/{uid}", token=admin, json={"is_active": True}, task=t)
        after_on = self.client.me(token, task=t)
        self.keep(t, {"login": login, "before": before, "deactivated": off.status_code, "after": after,
                      "sign_in_while_deactivated": sign_in[0], "reactivated": on.status_code,
                      "old_session_after_reactivation": after_on, "met": before == 200 and after == 401 and after_on == 401})

    def idle(self, login="h6-editor"):
        t = "idle"
        _, s1, _ = self.sign_in(login, task=t)
        t1 = now()
        _, s2, _ = self.sign_in(login, task=t)
        t2 = now()
        hashes = {hashlib.sha256(x.encode()).hexdigest() for x in (s1, s2)}
        stored = psql("select token_hash from sign_in_sessions s join users u on u.id = s.user_id where u.email = '"
                      + self.who(login)[0].lower() + "'").splitlines()
        kept_on_server = {"hashes_of_both_tokens_stored": hashes <= set(stored),
                          "raw_token_stored": any(x in stored for x in (s1, s2))}
        _sleep_until_wall(t1 + _seconds(IDLE_S - 30))
        a1 = self.client.me(s1, task=t)
        e1 = (now() - t1).total_seconds()
        _sleep_until_wall(t2 + _seconds(IDLE_S + 30))
        a2 = self.client.me(s2, task=t)
        e2 = (now() - t2).total_seconds()
        attempts = [{"elapsed_s": e1, "accepted": a1 == 200, "status": a1}, {"elapsed_s": e2, "accepted": a2 == 200, "status": a2}]
        self.keep(t, {"login": login, "attempts": attempts, "server_side": kept_on_server,
                      **decide_expiry(attempts, limit_s=IDLE_S)})

    # The links shown nowhere ------------------------------------------------------------------------------------------

    def links_hidden(self):
        t = "links_hidden"
        # A session of its own: the one the other tasks used may have been idle past 30 minutes (try 2).
        _, admin = self.client.sign_in("admin@kestrava.example", os.environ["WIKI_EVAL_ADMIN_PASSWORD"], task="admin")
        texts = list(self.issuing_responses)
        seen = []
        doc = self.client.request("GET", "/openapi.json", token=admin, task=t).json()
        users = self.client.request("GET", "/users", token=admin, task=t).json()
        invitations = self.client.request("GET", "/invitations", token=admin, task=t).json()
        for path, ops in doc["paths"].items():
            if "get" not in ops:
                continue
            candidates = []
            if "{" not in path:
                candidates = [path]
            elif re.fullmatch(r"/users/\{user_id\}/[a-z-]+", path):
                candidates = [path.replace("{user_id}", u["id"]) for u in users]
            elif "{invitation_id}" in path:
                candidates = [path.replace("{invitation_id}", i["id"]) for i in invitations]
            for p in candidates:
                r = self.client.request("GET", p, token=admin, task=t)
                seen.append({"path": p.split("/")[1] + ("/..." if p.count("/") > 1 else ""), "status": r.status_code})
                texts.append(r.text)
        # The security events, all pages.
        page, pages = 1, 1
        while page <= pages:
            r = self.client.request("GET", f"/admin/security-events?page={page}", token=admin, task=t)
            texts.append(r.text)
            if r.status_code != 200:
                break
            pages = r.json()["pages"]
            page += 1
        events_pages = page - 1
        # The pages of the web client the administrator opens.
        for p in ("/admin/users", "/admin/security-events", "/admin/sign-in-settings", "/dashboard"):
            r = self.client.request("GET", p, url=f"{SITE}{p}", token=admin, task=t)
            texts.append(r.text)
        found = tokens_found(texts, self.link_tokens)
        self.keep(t, {"link_tokens": len(self.link_tokens), "responses_searched": len(texts), "security_event_pages": events_pages,
                      "routes": sorted({s["path"] for s in seen}), "found": found, "met": found == 0 and bool(self.link_tokens)})
        # Kept for the logs check of the caller, in memory only.

    TASKS = ("lockout_wait", "unlock_expiry", "idle", "reset_expiry", "four_then_success", "unlock_link", "reset",
             "activation", "logout", "password_change", "deactivation")

    def run(self, tasks: tuple[str, ...] = TASKS, logins: dict[str, str] | None = None) -> None:
        logins = logins or {}
        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = {name: pool.submit(self._guard, name, (lambda n=name: getattr(self, n)(login=logins[n]))
                                         if name in logins else getattr(self, name)) for name in tasks}
            for f in futures.values():
                f.result()
        self._guard("links_hidden", self.links_hidden)
        self.keep("tokens", decide_tokens(self.session_tokens))
        # The logs of the api and the proxy searched for the link tokens (outside the application's pages).
        logs = subprocess.run(shlex.split(os.environ["C"]) + ["logs", "--no-color", "api", "worker", "proxy", "web"],
                              capture_output=True, text=True).stdout
        self.keep("links_in_logs", {"found": tokens_found([logs], self.link_tokens), "log_bytes": len(logs)})

    def _guard(self, name, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - one task's failure is written, the others go on
            self.keep(name + "_error", {"error": f"{type(e).__name__}: {str(e)[:300]}"})


def _lockout_len():
    from datetime import timedelta
    return timedelta(seconds=LOCKOUT_S)


def _seconds(s: float):
    from datetime import timedelta
    return timedelta(seconds=s)


def _sleep_until_wall(at: datetime) -> None:
    while True:
        left = (at - now()).total_seconds()
        if left <= 0:
            return
        time.sleep(min(left, 30))


def _code(r: httpx.Response):
    try:
        b = r.json()
        return b.get("code") if isinstance(b, dict) else None
    except ValueError:
        return None


def _requirement(r: httpx.Response):
    try:
        b = r.json()
        return b.get("requirement") or b.get("code") if isinstance(b, dict) else None
    except ValueError:
        return None


def sign_in_steps(args) -> None:
    tasks = tuple(args.tasks.split(",")) if args.tasks else Steps.TASKS
    logins = dict(kv.split("=", 1) for kv in args.logins.split(",")) if args.logins else {}
    Steps(args).run(tasks, logins)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="python -m evaluation.verification.v08_auth")
    sub = parser.add_subparsers(required=True)
    for name, fn in (("long-session", long_session), ("headers", headers), ("sign-in", sign_in_steps)):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
        p.add_argument("--passwords", required=True)
        p.add_argument("--ca", default=os.environ.get("CA", "var/wikiverify-root.crt"))
        p.add_argument("--mail", default=os.environ.get("WIKI_EVAL_MAIL", "http://127.0.0.1:8025"))
        p.add_argument("--login", default={"long-session": "one-hub-1", "headers": "h2-admin"}.get(name, ""))
        if name == "sign-in":
            p.add_argument("--tasks", default="", help="comma-separated tasks of Steps (default: all)")
            p.add_argument("--logins", default="", help="task=login,... in place of a task's default account")
        p.set_defaults(fn=fn)
    args = parser.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
