"""N04 (Table 15, row "NFR-05 to NFR-07, NFR-11"): the hub and member of the walkthrough, and the search of the logs.

    .venv/bin/python evaluation/verification/nfr_n04.py --out <folder> --ca-file var/wikiverify-root.crt setup
    .venv/bin/python evaluation/verification/nfr_n04.py --out <folder> --ca-file ... logs [--needles <file> ...]

`setup`: the first system administrator makes a hub with two pages, waits until both are indexed (a version the
content scan holds is approved, and that is said), invites a member through the mail catcher and makes them an
editor of the hub. Writes `<out>/setup.json` (with the member's password: not committed).

`logs`: the member asks questions with marker words in question, page and answer; a failed sign-in with a marker
password, a password reset asked for and an invitation opened through the web client's page (link tokens in a URL);
a request with the member's session cookie while the API is stopped and an emailed link opened while the web client
is stopped (the reverse proxy logs a request it cannot pass on).
Then every container's log of the project is read (`$C logs`, every service, profiles included) and searched for:
every secret file's content, the session tokens and link tokens of these flows (and those in `--needles` files, which
the browser walkthrough writes), the marker words, the question texts, the passages and the answers' sentences.
Writes `<out>/logs/<service>.log` (not committed), `<out>/logs/flows.json` and `<out>/logs/counts.json`: per needle
its kind, a label and the first 8 hex digits of its SHA-256, never its value when it is a secret.

The environment gives the Compose command (`C`) as `nfr-environment.md`, block 0.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from evaluation.harness.api import ApiError, Wiki, events_of  # noqa: E402
from evaluation.harness.mail import MailCatcher  # noqa: E402

ADMIN = "admin@kestrava.example"
MEMBER = "n04.member@kestrava.example"
INDEXING_WAIT = 3600

# Marker words: in no model's vocabulary, so a hit in a log is the wiki's doing.
PAGE_MARKER = "ZORVEXIAN"       # only in the page's text (a passage)
ANSWER_MARKER = "QUELDRAMIT"    # in the page; the answer to question 1 must say it
QUESTION_MARKER = "BRIVANTHOL"  # only in the questions
PASSWORD_MARKER = "Wrong-" + "MAVRILOQUE" + "-password-1"

GUIDE = (
    "<h2>Office hours</h2><p>The Vilnius office of Kestrava is open on working days from 07:30 to 19:00. "
    "The front desk is staffed from 08:00 to 17:00.</p>"
    f"<h2>Access cards</h2><p>A lost access card is reported to the front desk and replaced within two working "
    f"days. The replacement costs 12 euros. The form for a replacement card is called the {ANSWER_MARKER} form.</p>"
    f"<h2>Archive room</h2><p>The archive room on the third floor is named {PAGE_MARKER} and is opened by the "
    f"office manager on Tuesdays.</p>"
)
BADGES = (
    "<h2>Visitor badges</h2><p>A visitor gets a paper badge at the front desk and hands it back when leaving. "
    "A visitor is accompanied by the employee they visit.</p>"
)
QUESTIONS = [
    f"What is the form for a replacement access card called? ({QUESTION_MARKER})",
    f"When is the front desk staffed? {QUESTION_MARKER}",
    f"What does the {QUESTION_MARKER} canteen serve on Fridays?",
]


@dataclass(frozen=True)
class Needle:
    kind: str    # secret file | session token | link token | marker | question | passage | answer | password tried
    label: str   # what it is, never its value when it is a secret
    value: str

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.value.encode()).hexdigest()[:8]


# A line of a PEM body is base64; the first and last lines of a key are the same in every key.
_PEM_EDGE = re.compile(r"^-----(BEGIN|END) [A-Z ]+-----$")
MIN_PART = 12


def needles_of_secret_file(name: str, content: str) -> list[Needle]:
    """What to look for of one secret file: its whole content, each line of it (a PEM's body lines, not its first and
    last), and of a database address the password in it, as written and decoded. Nothing shorter than 12 characters,
    which would be found by chance; an empty file gives nothing."""
    found: dict[str, str] = {}
    whole = content.strip()
    lines = [line.strip() for line in whole.splitlines() if line.strip()]
    if len(lines) == 1:
        found[whole] = "whole"
    for n, line in enumerate(lines, 1):
        if not _PEM_EDGE.match(line):
            found.setdefault(line, f"line {n}")
        if "://" in line:
            password = urlsplit(line).password
            if password:
                found.setdefault(password, f"line {n}, the password")
                found.setdefault(unquote(password), f"line {n}, the password decoded")
    return [Needle("secret file", f"{name} ({part})", value) for value, part in found.items() if len(value) >= MIN_PART]


def sentences_of(text: str) -> list[str]:
    """The pieces of a text to look for: its sentences of 20 characters or more, without tags."""
    plain = re.sub(r"<[^>]+>", " ", text)
    pieces = [re.sub(r"\s+", " ", piece).strip() for piece in re.split(r"(?<=[.!?])\s+", plain)]
    return [piece for piece in pieces if len(piece) >= 20]


def count_needles(logs: dict[str, str], needles: list[Needle]) -> list[dict]:
    """Per needle: how often each service's log holds it, exactly as written (case kept). The value is given only
    for what is no secret."""
    open_kinds = {"marker", "question", "passage", "answer"}
    rows = []
    for needle in needles:
        per_service = {service: text.count(needle.value) for service, text in logs.items()}
        rows.append({
            "kind": needle.kind,
            "label": needle.label,
            "sha256_8": needle.digest,
            "length": len(needle.value),
            **({"value": needle.value} if needle.kind in open_kinds else {}),
            "total": sum(per_service.values()),
            "services": {service: n for service, n in per_service.items() if n},
        })
    return rows


def summary_of(rows: list[dict]) -> dict[str, dict[str, int]]:
    """Per kind: needles looked for, needles found, occurrences."""
    out: dict[str, dict[str, int]] = {}
    for row in rows:
        kind = out.setdefault(row["kind"], {"needles": 0, "found": 0, "occurrences": 0})
        kind["needles"] += 1
        kind["found"] += row["total"] > 0
        kind["occurrences"] += row["total"]
    return out


# ---------------------------------------------------------------------------------------------------------------------


def compose() -> list[str]:
    return shlex.split(os.environ["C"])


def wiki_of(args) -> Wiki:
    return Wiki(args.url, verify=args.ca_file, timeout=httpx.Timeout(30.0, read=1800.0))


def wait_indexed(admin, hub_id: str, path: str, said: list[str]) -> str:
    """The page's index state once it ended; a version the content scan holds is approved by the hub administrator."""
    for _ in range(3):
        state = admin.wait_indexed(path, timeout=INDEXING_WAIT)[0]
        if state != "held":
            return state
        for entry in admin.get(f"/hubs/{hub_id}/needs-attention"):
            version = entry.get("version_id") or entry.get("id")
            admin.post(f"/hubs/{hub_id}/needs-attention/{version}/approve")
            said.append(f"{path}: version {version} was held by the content scan and approved")
    return state


def setup(args) -> None:
    out = Path(args.out)
    wiki = wiki_of(args)
    admin = wiki.sign_in(ADMIN, os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
    me = next(u for u in admin.get("/users") if u["email"] == ADMIN)
    hub = admin.post("/hubs", json={"name": "Kestrava office", "description": "The hub of N04's walkthrough.",
                                    "hub_administrator_id": me["id"], "policy": "local_only"})
    said: list[str] = []
    pages = {}
    for title, content in (("Office guide", GUIDE), ("Visitor badges", BADGES)):
        page = admin.post(f"/hubs/{hub['id']}/pages", json={"title": title, "content": content})
        started = time.monotonic()
        state = wait_indexed(admin, hub["id"], f"/hubs/{hub['id']}/pages/{page['id']}", said)
        print(f"{title}: {state} after {time.monotonic() - started:.0f} s", flush=True)
        pages[title] = {"id": page["id"], "index_state": state}
    admin.post("/invitations", json={"email": MEMBER, "role": "user"})
    token = MailCatcher(os.environ.get("WIKI_EVAL_MAIL", "http://127.0.0.1:8025")).invitation_token(MEMBER)
    password = secrets.token_urlsafe(24)
    wiki.accept_invitation(token, "Nora Member", password, email=MEMBER).post("/auth/sign-out")
    admin.post(f"/hubs/{hub['id']}/members", json={"email": MEMBER, "role": "editor"})
    out.mkdir(parents=True, exist_ok=True)
    (out / "setup.json").write_text(json.dumps({
        "hub_id": hub["id"], "hub_name": hub["name"], "pages": pages, "member": MEMBER, "member_role": "editor",
        "member_password": password, "approved": said,
    }, indent=2), encoding="utf-8")
    print(json.dumps({"hub": hub["id"], "pages": pages, "approved": said}))


def cookie_values(session) -> list[str]:
    return [cookie.value for cookie in session._client.cookies.jar if cookie.value]


def logs(args) -> None:
    out = Path(args.out) / "logs"
    out.mkdir(parents=True, exist_ok=True)
    made = json.loads((Path(args.out) / "setup.json").read_text(encoding="utf-8"))
    wiki = wiki_of(args)
    mail = MailCatcher(os.environ.get("WIKI_EVAL_MAIL", "http://127.0.0.1:8025"))
    needles: list[Needle] = []
    flows: dict = {"questions": []}

    # 1. Questions with marker words, asked by the member.
    member = wiki.sign_in(made["member"], made["member_password"])
    needles += [Needle("session token", f"the member's session of the flows, cookie {n}", v)
                for n, v in enumerate(cookie_values(member), 1)]
    member.acknowledge_notice()
    chat = member.post("/chat/sessions", json={"hub_id": made["hub_id"]})
    for question in QUESTIONS:
        asked = time.monotonic()
        with member.ask(chat["id"], question) as response:
            events = list(events_of(response)) if response.status_code == 200 else []
            status = response.status_code
        # What the model wrote: the sentences shown, and those the checking took away again.
        sentences = [e.get("text") or e.get("content") or "" for e in events if e["type"] in ("sentence", "removed")]
        ended = [e for e in events if e["type"] in ("done", "not_found", "error")]
        flows["questions"].append({"question": question, "status": status, "seconds": round(time.monotonic() - asked, 1),
                                   "sentences": sentences, "ended": ended,
                                   "events": sorted({e["type"] for e in events})})
        print(f"{status} {time.monotonic() - asked:.0f} s: {question!r} -> {sentences}", flush=True)
        needles.append(Needle("question", f"question {len(flows['questions'])}, whole", question))
        needles += [Needle("answer", f"answer {len(flows['questions'])}, a sentence", s)
                    for s in sentences if len(s) >= 20]
    needles += [Needle("session token", "the member's session after the questions", v)
                for v in cookie_values(member) if v not in {n.value for n in needles}]

    # 2. A failed sign-in, a password reset asked for, an invitation opened in the web client's page.
    failed = wiki.session().raw("POST", "/auth/token", data={"username": made["member"], "password": PASSWORD_MARKER})
    flows["failed_sign_in"] = failed.status_code
    needles.append(Needle("password tried", "the password of the failed sign-in", PASSWORD_MARKER))
    reset = wiki.session().raw("POST", "/auth/password-reset", json={"email": made["member"]})
    flows["password_reset_asked"] = reset.status_code
    admin = wiki.sign_in(ADMIN, os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
    needles += [Needle("session token", f"the administrator's session of the flows, cookie {n}", v)
                for n, v in enumerate(cookie_values(admin), 1)]
    invited = "n04.invited@kestrava.example"
    try:
        admin.post("/invitations", json={"email": invited, "role": "user"})
    except ApiError as error:
        flows["invitation"] = str(error)[:200]
    site = wiki.origin
    with httpx.Client(verify=args.ca_file, timeout=60.0, follow_redirects=True) as browser:
        for kind, link, email in (("reset-password", "reset-password", made["member"]),
                                  ("accept-invitation", "accept-invitation", invited)):
            try:
                token = mail.token(email, link, tries=15)
            except RuntimeError as error:
                flows[f"{kind}_link"] = str(error)
                continue
            needles.append(Needle("link token", f"the {kind} link emailed to {email}", token))
            # The page of the web client the emailed link opens: the token is in the URL, through proxy and web.
            flows[f"{kind}_link"] = browser.get(f"{site}/{link}?token={token}").status_code
    # The same with the service behind the reverse proxy stopped: the proxy then logs the request it could not pass
    # on, with its address and headers. The member's session cookie to the API, an emailed link to the web client.
    reset_token = next((n.value for n in needles if n.kind == "link token" and "reset-password" in n.label), None)
    for service, ask in (
        ("api", lambda: member.raw("GET", "/auth/me").status_code),
        ("web", lambda: httpx.get(f"{site}/reset-password?token={reset_token}", verify=args.ca_file, timeout=60.0).status_code),
    ):
        subprocess.run([*compose(), "stop", service], cwd=ROOT, check=True, capture_output=True)
        try:
            flows[f"asked_with_{service}_stopped"] = ask()
        except Exception as error:  # the answer does not matter, the proxy's log line does
            flows[f"asked_with_{service}_stopped"] = repr(error)[:200]
        finally:
            subprocess.run([*compose(), "start", service], cwd=ROOT, check=True, capture_output=True)
    for _ in range(60):
        health = subprocess.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", "wikiverify-api-1"],
                                capture_output=True, text=True).stdout.strip()
        if health == "healthy":
            break
        time.sleep(3)

    # Every link token the mail catcher holds (the member's own invitation, used at setup, included).
    with httpx.Client(timeout=30.0) as catcher:
        base = os.environ.get("WIKI_EVAL_MAIL", "http://127.0.0.1:8025")
        for message in catcher.get(f"{base}/api/v1/messages", params={"limit": 500}).json().get("messages", []):
            body = catcher.get(f"{base}/api/v1/message/{message['ID']}").json()
            for token in re.findall(r"\?token=([A-Za-z0-9_-]+)", f"{body.get('Text', '')}\n{body.get('HTML', '')}"):
                if token not in {n.value for n in needles}:
                    needles.append(Needle("link token", f"a link emailed, message of {message['Created']}", token))

    # 3. What is no flow's: the secret files, the marker words, the passages, the browser tests' needles.
    for file in sorted((ROOT / "secrets").rglob("*")):
        if file.is_file():
            public = file.suffix == ".crt" or file.name == "postgres_certificate"
            found = needles_of_secret_file(str(file.relative_to(ROOT)), file.read_text(encoding="utf-8", errors="replace"))
            needles += [Needle("certificate (public)", n.label, n.value) if public else n for n in found]
    needles += [Needle("marker", f"marker word of the {what}", word) for what, word in
                (("page", PAGE_MARKER), ("page and answer", ANSWER_MARKER), ("questions", QUESTION_MARKER))]
    for title, content in (("Office guide", GUIDE), ("Visitor badges", BADGES)):
        needles += [Needle("passage", f"{title}, a sentence", s) for s in sentences_of(content)]
    for extra in args.needles or []:
        for item in json.loads(Path(extra).read_text(encoding="utf-8")):
            needles.append(Needle(item["kind"], item["label"], item["value"]))
    seen: set[tuple[str, str]] = set()
    needles = [n for n in needles if not ((n.kind, n.value) in seen or seen.add((n.kind, n.value)))]

    # 4. Every container's log of the project.
    time.sleep(5)
    services = subprocess.run([*compose(), "--profile", "*", "config", "--services"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.split()
    texts: dict[str, str] = {}
    for service in sorted(services):
        got = subprocess.run([*compose(), "--profile", "*", "logs", "--no-color", "--no-log-prefix", service],
                             cwd=ROOT, capture_output=True, text=True, errors="replace")
        texts[service] = got.stdout + got.stderr
        (out / f"{service}.log").write_text(texts[service], encoding="utf-8")
    # The containers of the project by Docker itself, so that one no service names (a one-off `run`) is not missed.
    containers = subprocess.run(["docker", "ps", "-a", "--filter", "label=com.docker.compose.project=wikiverify",
                                 "--format", "{{.Names}}"], check=True, capture_output=True, text=True).stdout.split()
    for container in sorted(containers):
        got = subprocess.run(["docker", "logs", container], capture_output=True, text=True, errors="replace")
        texts[f"container {container}"] = got.stdout + got.stderr

    rows = count_needles(texts, needles)
    (out / "flows.json").write_text(json.dumps(flows, indent=2, ensure_ascii=False), encoding="utf-8")
    result = {
        "sources": {name: {"bytes": len(text.encode()), "lines": text.count("\n")} for name, text in texts.items()},
        "summary": summary_of(rows),
        "needles": rows,
    }
    (out / "counts.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
    for row in rows:
        if row["total"]:
            print("FOUND", row["kind"], "|", row["label"], "|", row["services"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    parser.add_argument("--url", default="https://localhost/api")
    parser.add_argument("--ca-file", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup")
    logs_parser = sub.add_parser("logs")
    logs_parser.add_argument("--needles", action="append")
    args = parser.parse_args()
    {"setup": setup, "logs": logs}[args.command](args)


if __name__ == "__main__":
    main()
