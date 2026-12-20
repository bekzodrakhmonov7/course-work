"""N05, part A (Table 15, row "NFR-08 to NFR-10"): a person's data exported and compared with the database, the
account pseudonymised and the name and email searched for everywhere.

    N=".venv/bin/python evaluation/verification/nfr_n05.py --out <folder> --ca-file var/wikiverify-root.crt --member-file <setup.json of N04>"
    $N prepare        # membership in a second hub, a question there, a failed sign-in, a password reset asked for
    $N export         # the member's own export and the administrator's, each compared with the database
    $N pseudonymise   # before and after: every table, the attachment store, what the API shows

The environment gives the Compose command (`C`) as `nfr-environment.md`, block 0. Writes into `<out>/data/`; the
exports hold a person's questions (test data) and no secret.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from evaluation.harness.api import Wiki, events_of  # noqa: E402

ADMIN = "admin@kestrava.example"
SECOND_HUB = "Kestrava finance"
SECOND_PAGE = (
    "<h2>Expense claims</h2><p>An expense claim at Kestrava is handed in by the fifth working day of the next month. "
    "Claims above 300 euros are signed by the head of finance.</p>"
)
SECOND_QUESTION = "Who signs an expense claim above 300 euros?"

# Per kind of personal data of thesis Table 4 (NFR-10): the key of the export, and the count the database holds.
# {user} is the person's id, {email} their address. A key of None: the export has no place for the kind.
KINDS: list[tuple[str, str | None, str]] = [
    ("account", "account", "SELECT count(*) FROM users WHERE id = '{user}'"),
    ("sessions", "sessions", "SELECT count(*) FROM sign_in_sessions WHERE user_id = '{user}'"),
    ("memberships", "memberships", "SELECT count(*) FROM hub_memberships WHERE user_id = '{user}'"),
    ("chats", "chat_sessions", "SELECT count(*) FROM chat_sessions WHERE user_id = '{user}'"),
    ("chat messages", "chat_sessions/messages",
     "SELECT count(*) FROM chat_messages m JOIN chat_sessions s ON s.id = m.session_id WHERE s.user_id = '{user}'"),
    ("records", "question_records", "SELECT count(*) FROM question_records WHERE asker_id = '{user}' AND kept_until > now()"),
    ("version authorship, pages", "page_versions", "SELECT count(*) FROM page_versions WHERE created_by_id = '{user}'"),
    ("version authorship, attachments (uploads)", "attachment_versions",
     "SELECT count(*) FROM attachment_versions WHERE created_by_id = '{user}'"),
]
# What else the database holds that points at the person: reported beside the kinds, not a kind of Table 4.
OTHER: list[tuple[str, str]] = [
    ("security events they caused", "SELECT count(*) FROM security_events WHERE actor_id = '{user}'"),
    ("security events about their account", "SELECT count(*) FROM security_events WHERE object_type = 'user' AND object_id = '{user}'"),
    ("invitations to their address", "SELECT count(*) FROM invitations WHERE lower(email) = lower('{email}')"),
    ("failed sign-ins counted for their address", "SELECT count(*) FROM failed_sign_ins WHERE lower(email) = lower('{email}')"),
    ("password resets asked for", "SELECT count(*) FROM password_resets WHERE user_id = '{user}'"),
    ("AI notice acknowledged", "SELECT count(*) FROM ai_notice_acknowledgments WHERE user_id = '{user}'"),
    ("authenticators", "SELECT count(*) FROM authenticators WHERE user_id = '{user}'"),
    ("remembered browsers", "SELECT count(*) FROM remembered_browsers WHERE user_id = '{user}'"),
    ("pages they made", "SELECT count(*) FROM pages WHERE created_by_id = '{user}'"),
    ("attachments they made", "SELECT count(*) FROM attachments WHERE created_by_id = '{user}'"),
    ("deletions by them", "SELECT count(*) FROM deletions WHERE deleted_by_id = '{user}'"),
]


def count_in_export(export: dict, key: str | None) -> int | None:
    """How many items of a kind the export holds; None when it has no such key (the kind is not exported)."""
    if key is None:
        return None
    if key == "account":
        return 1 if export.get("account") else None
    if "/" in key:
        outer, inner = key.split("/")
        return None if outer not in export else sum(len(item[inner]) for item in export[outer])
    return None if key not in export else len(export[key])


def compare(export: dict, held: dict[str, int]) -> list[dict]:
    """Per kind: what the database holds, what the export holds, and whether the export is complete for it."""
    rows = []
    for kind, key, _ in KINDS:
        exported = count_in_export(export, key)
        rows.append({"kind": kind, "export_key": key, "database": held[kind], "export": exported,
                     "complete": exported is not None and exported == held[kind]})
    return rows


def hits(needles: dict[str, str], texts: dict[str, list[str]]) -> dict[str, dict[str, int]]:
    """Per needle (by its label) the places whose lines hold it, in any letter case, with the number of lines."""
    found: dict[str, dict[str, int]] = {}
    for label, needle in needles.items():
        low = needle.lower()
        found[label] = {place: n for place, lines in texts.items() if (n := sum(low in line.lower() for line in lines))}
    return found


def compose() -> list[str]:
    return shlex.split(os.environ["C"])


def psql(sql: str) -> str:
    command = [*compose(), "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "wiki", "-X", "-q", "-A", "-t",
               "-v", "ON_ERROR_STOP=1", "-c", sql]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def held_counts(queries, user: str, email: str) -> dict[str, int]:
    return {row[0]: int(psql(row[-1].format(user=user, email=email))) for row in queries}


def tables_as_text() -> dict[str, list[str]]:
    """Every table of the database, each row as one line of JSON (every column, text or not)."""
    names = psql("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1").splitlines()
    return {f"table {t}": psql(f'COPY (SELECT row_to_json(t)::text FROM "{t}" t) TO STDOUT').splitlines() for t in names}


def store_as_text() -> dict[str, list[str]]:
    """The attachment store: its files' names with owner, mode and size, and the lines of the files that hold text."""
    def inside(script: str) -> list[str]:
        command = [*compose(), "exec", "-T", "api", "sh", "-c", script]
        return subprocess.run(command, check=True, capture_output=True, text=True, errors="replace").stdout.splitlines()
    return {
        "attachment store, names and metadata": inside('ls -lanR "$WIKI_ATTACHMENTS_DIR"'),
        "attachment store, files' bytes": inside('find "$WIKI_ATTACHMENTS_DIR" -type f -exec cat {} +'),
    }


def wiki_of(args) -> Wiki:
    return Wiki(args.url, verify=args.ca_file, timeout=httpx.Timeout(30.0, read=1800.0))


def member_of(args) -> dict:
    made = json.loads(Path(args.member_file).read_text(encoding="utf-8"))
    return {"email": made["member"], "password": made["member_password"], "hub_id": made["hub_id"],
            "pages": made["pages"]}


def write(out: Path, name: str, data) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def prepare(args) -> None:
    wiki, member = wiki_of(args), member_of(args)
    admin = wiki.sign_in(ADMIN, os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
    me = next(u for u in admin.get("/users") if u["email"] == ADMIN)
    hub = admin.post("/hubs", json={"name": SECOND_HUB, "description": "The second hub of N05's test person.",
                                    "hub_administrator_id": me["id"], "policy": "local_only"})
    page = admin.post(f"/hubs/{hub['id']}/pages", json={"title": "Expense claims", "content": SECOND_PAGE})
    path = f"/hubs/{hub['id']}/pages/{page['id']}"
    state = admin.wait_indexed(path, timeout=3600)[0]
    if state == "held":
        for entry in admin.get(f"/hubs/{hub['id']}/needs-attention"):
            admin.post(f"/hubs/{hub['id']}/needs-attention/{entry.get('version_id') or entry.get('id')}/approve")
        state = admin.wait_indexed(path, timeout=3600)[0]
    admin.post(f"/hubs/{hub['id']}/members", json={"email": member["email"], "role": "viewer"})
    person = wiki.sign_in(member["email"], member["password"])
    chat = person.post("/chat/sessions", json={"hub_id": hub["id"]})
    started = time.monotonic()
    with person.ask(chat["id"], SECOND_QUESTION) as response:
        events = [e for e in events_of(response) if e["type"] in ("sentence", "not_found", "error", "done")]
    failed = wiki.session().raw("POST", "/auth/token", data={"username": member["email"], "password": "Not-the-password-1"})
    reset = wiki.session().raw("POST", "/auth/password-reset", json={"email": member["email"]})
    made = {"second_hub": hub["id"], "page": page["id"], "index_state": state, "role": "viewer",
            "question": SECOND_QUESTION, "seconds": round(time.monotonic() - started, 1), "events": events,
            "failed_sign_in": failed.status_code, "password_reset_asked": reset.status_code}
    write(Path(args.out) / "data", "prepare.json", made)
    print(json.dumps(made, ensure_ascii=False))


def export(args) -> None:
    out, wiki, member = Path(args.out) / "data", wiki_of(args), member_of(args)
    admin = wiki.sign_in(ADMIN, os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
    person = wiki.sign_in(member["email"], member["password"])
    user = person.get("/auth/me")
    held = held_counts(KINDS, user["id"], user["email"])
    other = held_counts(OTHER, user["id"], user["email"])
    own = person.get(f"/users/{user['id']}/personal-data")
    by_admin = admin.get(f"/users/{user['id']}/personal-data")
    # The same counts again: the export itself must have changed nothing it counts.
    held_after = held_counts(KINDS, user["id"], user["email"])
    another = person.raw("GET", f"/users/{admin.get('/auth/me')['id']}/personal-data").status_code
    nobody = wiki.session().raw("GET", f"/users/{user['id']}/personal-data").status_code
    write(out, "export-own.json", own)
    write(out, "export-by-administrator.json", by_admin)
    ids = {"hub ids of the memberships equal":
           sorted(m["hub_id"] for m in own["memberships"])
           == sorted(psql(f"SELECT hub_id FROM hub_memberships WHERE user_id = '{user['id']}'").splitlines()),
           "ids of the question records equal":
           sorted(r["id"] for r in own["question_records"])
           == sorted(psql(f"SELECT id FROM question_records WHERE asker_id = '{user['id']}' AND kept_until > now()").splitlines()),
           "ids of the page versions equal":
           sorted(v["id"] for v in own["page_versions"])
           == sorted(psql(f"SELECT id FROM page_versions WHERE created_by_id = '{user['id']}'").splitlines())}
    result = {
        "user": user["id"], "database_before": held, "database_after": held_after, "also_in_the_database": other,
        "own_export": compare(own, held), "administrators_export": compare(by_admin, held),
        "administrators_export_says": by_admin.get("not_included"), "keys_of_the_export": sorted(own), "ids": ids,
        "another_persons_export_asked_by_the_member": another, "export_asked_without_a_session": nobody,
    }
    write(out, "export-compared.json", result)
    print(json.dumps(result, indent=1, ensure_ascii=False))


def every_page(session, path: str, key: str) -> list:
    """Every item of a list the API gives page by page."""
    items, page = [], 1
    while True:
        found = session.get(path, params={"page": page})
        items += found[key]
        if page >= found["pages"]:
            return items
        page += 1


def shown(admin, user_id: str, member: dict, hubs: list[str]) -> dict:
    """What the API shows of the person: the account, the question records, the security events, the versions."""
    account = next(u for u in admin.get("/users") if u["id"] == user_id)
    records = [r for hub in hubs for r in every_page(admin, f"/hubs/{hub}/question-records", "records")]
    events = every_page(admin, "/admin/security-events", "events")
    versions = []
    for title, page in member["pages"].items():
        versions += admin.get(f"/hubs/{member['hub_id']}/pages/{page['id']}/versions")
    return {"account": account, "question_records": records, "security_events": events, "page_versions": versions}


def pseudonymise(args) -> None:
    out, wiki, member = Path(args.out) / "data", wiki_of(args), member_of(args)
    admin = wiki.sign_in(ADMIN, os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
    person = wiki.sign_in(member["email"], member["password"])
    user = person.get("/auth/me")
    wiki.session().raw("POST", "/auth/token", data={"username": member["email"], "password": "Not-the-password-1"})
    hubs = psql(f"SELECT hub_id FROM hub_memberships WHERE user_id = '{user['id']}'").splitlines()
    first, _, last = user["full_name"].partition(" ")
    needles = {"email": user["email"], "email before @": user["email"].split("@")[0], "name": user["full_name"],
               "first name": first}
    result: dict = {"user": user["id"], "needles": needles, "last name alone": f"{last!r} is not searched: an everyday word"}
    for moment in ("before", "after"):
        if moment == "after":
            refused = person.raw("POST", f"/users/{user['id']}/pseudonymise").status_code
            answer = admin.post(f"/users/{user['id']}/pseudonymise")
            again = admin.post(f"/users/{user['id']}/pseudonymise")
            result["pseudonymise"] = {
                "asked_by_the_member": refused, "answer": answer, "asked_again_same": again == answer,
                "old_session_after": person.raw("GET", "/auth/me").status_code,
                "sign_in_with_old_address": wiki.session().raw("POST", "/auth/token", data={"username": member["email"], "password": member["password"]}).status_code,
                "sign_in_with_pseudonym": wiki.session().raw("POST", "/auth/token", data={"username": answer["email"], "password": member["password"]}).status_code,
                "sessions_left": int(psql(f"SELECT count(*) FROM sign_in_sessions WHERE user_id = '{user['id']}'")),
            }
            needles_after = needles | {"pseudonym name": answer["full_name"], "pseudonym email": answer["email"]}
        texts = tables_as_text() | store_as_text()
        view = shown(admin, user["id"], member, hubs)
        write(out, f"api-shows-{moment}.json", view)
        texts |= {f"API, {part}": [json.dumps(item, ensure_ascii=False) for item in (items if isinstance(items, list) else [items])]
                  for part, items in view.items()}
        result[moment] = {"hits": hits(needles if moment == "before" else needles_after, texts),
                          "searched": {place: len(lines) for place, lines in texts.items()}}
    write(out, "pseudonymise.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "needles"} | {"after": result["after"]["hits"], "before": result["before"]["hits"]}, indent=1, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    parser.add_argument("--url", default="https://localhost/api")
    parser.add_argument("--ca-file", default="var/wikiverify-root.crt")
    parser.add_argument("--member-file", required=True, help="setup.json of N04: the member, their password, their hub")
    parser.add_argument("command", choices=("prepare", "export", "pseudonymise"))
    args = parser.parse_args()
    {"prepare": prepare, "export": export, "pseudonymise": pseudonymise}[args.command](args)


if __name__ == "__main__":
    main()
