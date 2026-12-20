"""N05, part B: one question asked of a newly installed wiki, with Python's standard library alone, so that it runs
in a clean host (or against one, `--connect <address>`: the wiki's name stays `localhost`, as installed).

    WIKI_ADMIN_PASSWORD=... python3 nfr_n05_ask.py --ca root.crt --email <first system administrator> [--connect 10.77.0.2]

As the first system administrator: lists the registered providers, makes a "local only" hub with one page, waits
until it is indexed (a version the content scan holds is approved, and that is said), acknowledges the AI notice,
asks one question and prints what came back, as JSON. Exit status 0 only when the answer came from an on-premises
model and says what the page says.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import socket
import ssl
import sys
import time

# The page and the question of the smoke check of nfr-environment.md, step 7, word for word.
PAGE = (
    "<h2>Office hours</h2><p>The Vilnius office of Kestrava is open on working days from 07:30 to 19:00. "
    "The front desk is staffed from 08:00 to 17:00.</p>"
    "<h2>Access cards</h2><p>A lost access card is reported to the front desk and replaced within two working "
    "days. The replacement costs 12 euros.</p>"
)
QUESTION = "How much does a replacement access card cost?"
EXPECTED = "12"


def events_of_lines(lines) -> list[dict]:
    """The events of an answer: each `data:` line of its stream, parsed."""
    return [json.loads(line[len("data: "):]) for line in lines if line.startswith("data: ")]


def cookies_of(headers: list[tuple[str, str]], held: dict[str, str]) -> dict[str, str]:
    """The cookies held after a response: each `Set-Cookie` replaces its name's value, an empty one removes it."""
    held = dict(held)
    for name, value in headers:
        if name.lower() == "set-cookie":
            key, _, rest = value.partition("=")
            held[key.strip()] = rest.split(";", 1)[0]
            if not held[key.strip()]:
                del held[key.strip()]
    return held


def judged(events: list[dict]) -> dict:
    """What an answer's events say: its text, the model that gave it, whether it is on premises and grounded."""
    done = next((e for e in events if e["type"] == "done"), {})
    model = done.get("model") or {}
    text = " ".join(e["content"] for e in events if e["type"] == "sentence" and e.get("content"))
    return {"answer": text, "model": model, "grounded": done.get("grounded"),
            "ends": [e["type"] for e in events if e["type"] in ("not_found", "error", "done")],
            "by_the_local_model": model.get("location") == "on_premises" and EXPECTED in text}


class Client:
    def __init__(self, name: str, connect: str, ca: str) -> None:
        self.name, self.connect, self.cookies = name, connect, {}
        self.context = ssl.create_default_context(cafile=ca)

    def request(self, method: str, path: str, *, json_body=None, form: str | None = None, read: bool = True):
        raw = socket.create_connection((self.connect, 443), timeout=3600)
        connection = http.client.HTTPSConnection(self.name, 443, timeout=3600, context=self.context)
        connection.sock = self.context.wrap_socket(raw, server_hostname=self.name)
        headers = {"Origin": f"https://{self.name}", "Host": self.name}
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        body = None
        if json_body is not None:
            body, headers["Content-Type"] = json.dumps(json_body).encode(), "application/json"
        if form is not None:
            body, headers["Content-Type"] = form.encode(), "application/x-www-form-urlencoded"
        connection.request(method, f"/api{path}", body=body, headers=headers)
        response = connection.getresponse()
        self.cookies = cookies_of(response.getheaders(), self.cookies)
        if not read:
            return response
        data = response.read().decode()
        connection.close()
        if response.status not in (200, 201, 204):
            raise SystemExit(f"{method} {path}: {response.status} {data[:500]}")
        return json.loads(data) if data else None


def main() -> None:
    from urllib.parse import urlencode

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ca", required=True, help="the reverse proxy's root certificate")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default="localhost", help="the wiki's address as installed (WIKI_DOMAIN)")
    parser.add_argument("--connect", default="127.0.0.1", help="where that name is reached")
    parser.add_argument("--hub", default="Clean host check")
    args = parser.parse_args()
    wiki = Client(args.name, args.connect, args.ca)
    wiki.request("POST", "/auth/token", form=urlencode({"username": args.email, "password": os.environ["WIKI_ADMIN_PASSWORD"]}))
    me = wiki.request("GET", "/auth/me")
    out: dict = {"providers": [{k: p.get(k) for k in ("name", "kind", "location", "address", "switched_off")}
                               for p in wiki.request("GET", "/admin/providers")]}
    hub = wiki.request("POST", "/hubs", json_body={"name": args.hub, "description": "N05: one question.",
                                                    "hub_administrator_id": me["id"], "policy": "local_only"})
    page = wiki.request("POST", f"/hubs/{hub['id']}/pages", json_body={"title": "Office guide", "content": PAGE})
    path, started, approved = f"/hubs/{hub['id']}/pages/{page['id']}", time.monotonic(), []
    while True:
        status = wiki.request("GET", path).get("index_status") or {}
        state = status.get("state")
        if state == "held" and not approved:
            for entry in wiki.request("GET", f"/hubs/{hub['id']}/needs-attention"):
                version = entry.get("version_id") or entry.get("id")
                wiki.request("POST", f"/hubs/{hub['id']}/needs-attention/{version}/approve")
                approved.append(version)
        elif state in ("done", "failed", "held", "rejected") or time.monotonic() - started > 3600:
            break
        time.sleep(5)
    out |= {"hub": hub["id"], "policy": hub.get("policy"), "index_state": state, "index_status": status,
            "seconds_to_index": round(time.monotonic() - started), "approved_after_hold": approved}
    notice = wiki.request("GET", "/ai-notice")
    if not notice["acknowledged"]:
        wiki.request("POST", "/ai-notice/acknowledgments", json_body={"version": notice["version"], "kept_days": notice["kept_days"]})
    chat = wiki.request("POST", "/chat/sessions", json_body={"hub_id": hub["id"]})
    asked = time.monotonic()
    response = wiki.request("POST", f"/chat/sessions/{chat['id']}/messages", json_body={"content": QUESTION}, read=False)
    events, first = [], None
    for raw_line in response:
        line = raw_line.decode().rstrip("\n")
        if line.startswith("data: "):
            event = json.loads(line[len("data: "):])
            if first is None and event["type"] == "sentence":
                first = round(time.monotonic() - asked, 1)
            events.append(event)
    out |= {"question": QUESTION, "status": response.status, "seconds_to_first_sentence": first,
            "seconds_to_answer": round(time.monotonic() - asked, 1), **judged(events),
            "events": [e for e in events if e["type"] in ("sentence", "removed", "unchecked", "not_found", "error", "done")]}
    print(json.dumps(out, indent=1, ensure_ascii=False))
    sys.exit(0 if out["by_the_local_model"] else 1)


if __name__ == "__main__":
    main()
