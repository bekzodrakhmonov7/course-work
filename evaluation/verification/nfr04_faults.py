"""NFR-04 (Table 15, row "NFR-04 (reliability)"): each fault once, in a hub of its own, with its own page and question.

    .venv/bin/python evaluation/verification/nfr04_faults.py --out <folder> --ca-file var/wikiverify-root.crt setup
    .venv/bin/python evaluation/verification/nfr04_faults.py --out <folder> --ca-file ... fault 1     (1 2 3 4a 4b 5 6 7)
    .venv/bin/python evaluation/verification/nfr04_faults.py --out <folder> --ca-file ... browser 7b  (Playwright; 7b 5c)
    .venv/bin/python evaluation/verification/nfr04_faults.py --out <folder> --ca-file ... pages       (pages added later)
    .venv/bin/python evaluation/verification/nfr04_faults.py --out <folder> --ca-file ... check <n>   (a plain question)

The environment gives the Compose command (`C`) and the superuser's psql (`PSQL`), as `nfr-environment.md`, block 0.

  1   kill the worker            during the indexing of a page's second version     (then `start worker`)
  2   restart the database       during indexing
  3   restart the API service    during indexing
  4a  restart the database       during a question, after the stream began
  4b  restart the database       during a question, before the first words
  5   restart the API service    during a question, after the stream began
  5b  restart the API service    during a question, before the first words
  5c  as 5b, the question asked in the web client by Playwright, with a screenshot
  6   stop the provider          during a question, after the stream began          (started again by hand: the GPU)
  7   pause the provider         during a question, before the first words, beyond the wait for the first words
  7b  as 7, the question asked in the web client by Playwright, with a screenshot

An indexing fault (1 to 3): the page has a small current version; a large second version is saved, and once the
worker has it the state is counted and hashed (`snapshot`), the fault made, and every `POLL_SECONDS` the page's
current version, the passages of each version and the work rows read (`timeline.jsonl`) until the second version is
current; a version the content scan holds is approved and that is said. Then the same text is saved as a page of
its own, indexed without a fault, and the passages compared. A question fault: the state counted and hashed, the
question asked, the fault made at its moment, the stream read to its end as the client sees it, the record read.

Each fault writes `<out>/fault-<key>/`: commands.jsonl, before.json, after.json, timeline.jsonl or stream.jsonl,
result.json (the deciding functions' verdicts).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shlex
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY))

POLL_SECONDS = 3
ADMIN = "admin@kestrava.example"
HUB_NAME = "N03 faults hub"
# The columns of a saved row that the wiki itself changes later (a version made current, a row touched).
TABLES = {
    "users": ("id", ["updated_at"]),
    "hubs": ("id", ["updated_at"]),
    "hub_memberships": ("hub_id::text || '/' || user_id::text", ["updated_at"]),
    "pages": ("id", ["updated_at", "current_version_id"]),
    "page_versions": ("id", ["is_latest", "has_been_current"]),
    "attachments": ("id", ["updated_at", "current_version_id"]),
    "attachment_versions": ("id", ["has_been_current"]),
    "chat_sessions": ("id", ["updated_at", "title"]),
    "chat_messages": ("id", ["updated_at"]),
    "question_records": ("id", []),
    "security_events": ("id", []),
}
INDEXING = {"1": ("kill", "worker"), "2": ("restart", "postgres"), "3": ("restart", "api")}
# key: (act, service, when: "stream" after the first event of the answer, or seconds after the response began)
QUESTION = {
    "4a": ("restart", "postgres", "stream"),
    "4b": ("restart", "postgres", 1.0),
    "5": ("restart", "api", "stream"),
    "5b": ("restart", "api", 1.0),
    "5c": ("restart", "api", 1.0),
    "6": ("stop", "ollama", "stream"),
    "7": ("pause", "ollama", 1.5),
    "7b": ("pause", "ollama", 1.5),
}
STOREROOMS = {"4a": "Velmora", "4b": "Durnick", "5": "Ostrel", "6": "Pavrin", "7": "Quelth", "7b": "Brimsey",
              "check": "Halvick", "5b": "Tessaly", "5c": "Corvane"}
BROWSER = ("7b", "5c")
FIRST_WORDS_WAIT_S = 120  # SR-12
PAUSED_AT_LEAST_S = 150


# ----- the deciding functions -----

def lost(before: dict, after: dict, *, leave_out: dict[str, set[str]] | None = None) -> dict:
    """What was saved before and is not there, or not the same, after: per table the keys missing and the keys whose
    row changed. `leave_out` names keys that are expected to change (the passages of the page under test)."""
    leave_out = leave_out or {}
    missing, changed, counts = {}, {}, {}
    for table, rows in before.items():
        now = after.get(table, {})
        own = [key for key in rows if key not in leave_out.get(table, set())]
        gone = [key for key in own if key not in now]
        other = [key for key in own if key in now and now[key] != rows[key]]
        counts[table] = {"before": len(rows), "after": len(now)}
        if gone:
            missing[table] = gone
        if other:
            changed[table] = other
    return {"met": not missing and not changed, "missing": missing, "changed": changed, "counts": counts}


def stayed_current(samples: list[dict], previous: str, new: str) -> dict:
    """"Previous version stays current until the job completes": in every reading taken before the new version's
    work was done the page's current version is the previous one, the previous one has its passages and the new one
    none; in the last reading the new version is current with its work done. A reading that failed (the database
    away) decides nothing and is counted."""
    read = [s for s in samples if not s.get("unreachable")]
    before_done = [s for s in read if s["work"].get(new) != "done"]
    wrong = [s["at"] for s in before_done
             if s["current"] != previous or s["passages"].get(new, 0) or not s["passages"].get(previous, 0)]
    after_fault = [s for s in before_done if s.get("after_fault")]
    last = read[-1] if read else None
    completed = bool(last) and last["current"] == new and last["work"].get(new) == "done" \
        and last["passages"].get(new, 0) > 0 and not last["passages"].get(previous, 0)
    return {
        "met": not wrong and bool(after_fault) and completed,
        "readings": len(samples), "unreachable": len(samples) - len(read),
        "readings_before_done": len(before_done), "of_them_after_the_fault": len(after_fault),
        "readings_where_the_previous_version_was_not_current": wrong, "completed": completed,
        "attempts": last["attempts"].get(new) if last else None,
    }


def passages_verdict(faulted: list[list], clean: list[list]) -> dict:
    """"No duplicate passages": the version's passage positions are unique, and it has as many passages, with the
    same text at each position, as a clean indexing of the same content. A row is [position, hash of the text]."""
    positions = [row[0] for row in faulted]
    unique = len(positions) == len(set(positions))
    return {
        "met": bool(faulted) and unique and len(faulted) == len(clean) and sorted(map(tuple, faulted)) == sorted(map(tuple, clean)),
        "passages": len(faulted), "positions_unique": unique, "clean_passages": len(clean),
        "same_text_at_each_position": sorted(map(tuple, faulted)) == sorted(map(tuple, clean)),
    }


def question_verdict(seen: dict, record: dict | None) -> dict:
    """"Error shown and question recorded". Shown: the stream carried an `error` event with a message, or the
    response was a refusal with a message; a connection that only broke carried no error (`carried` says which).
    Recorded: the question's record exists, and `end` is how it says the question ended."""
    errors = [e for e in seen.get("events", []) if e.get("type") == "error" and e.get("content")]
    if errors:
        carried, message = "error event", errors[-1]["content"]
    elif seen.get("status") and seen["status"] >= 400:
        carried, message = f"response {seen['status']}", seen.get("body")
    elif seen.get("exception"):
        carried, message = "connection broken", seen["exception"]
    elif any(e.get("type") in ("done", "not_found") for e in seen.get("events", [])):
        carried, message = "answer completed", None
    else:
        carried, message = "stream ended without an end", None
    return {
        "error_shown": {"met": carried.startswith(("error event", "response")), "carried": carried, "message": message},
        "recorded": {"met": record is not None, "end": record and record.get("end"),
                     "reason": record and record.get("reason")},
    }


# ----- text the content scan passes: statements, no request to anyone -----

def facts(seed: int, paragraphs: int) -> str:
    """`paragraphs` paragraphs of plain statements about rooms of an office, the same for the same seed."""
    rng = random.Random(seed)
    cities, sides = ["Vilnius", "Kaunas", "Klaipeda"], ["north", "south", "east", "west"]
    teams = ["finance", "design", "support", "research", "delivery", "training", "contracts", "facilities"]
    things = ["folding chairs", "desk lamps", "network cables", "whiteboard markers", "paper reams", "spare keyboards",
              "label printers", "first aid kits", "extension leads", "monitor stands"]
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October"]
    out = []
    for n in range(paragraphs):
        if n % 8 == 0:
            out.append(f"<h2>Wing {chr(65 + (n // 8) % 26)}{seed}, section {n // 8 + 1}</h2>")
        room = 100 + rng.randrange(900)
        out.append(
            f"<p>Room {room} on floor {rng.randrange(1, 9)} of the {rng.choice(cities)} office seats "
            f"{rng.randrange(2, 40)} people and has a {rng.choice([43, 55, 65, 75])}-inch screen. "
            f"The {rng.choice(teams)} team keeps {rng.randrange(2, 90)} {rng.choice(things)} in cabinet "
            f"{rng.randrange(1, 60)} of that room. The meter of room {room} showed {rng.randrange(100, 9000)} "
            f"kilowatt-hours at the end of {rng.choice(months)}. Its window faces {rng.choice(sides)}, the room was "
            f"last painted in {rng.randrange(2012, 2026)}, and its inventory number is {seed}-{n:04d}.</p>"
        )
    return "".join(out)


def storeroom(name: str) -> tuple[str, str]:
    """A small page about a storeroom with an invented name, and a question whose answer is a dozen sentences."""
    rng = random.Random(name)
    shelves = "".join(
        f"<p>Shelf {n} of the {name} storeroom holds {rng.randrange(3, 80)} "
        f"{rng.choice(['lantern fuses', 'cable drums', 'junction boxes', 'mast clamps', 'seal kits', 'safety vests'])} "
        f"in crate {rng.randrange(100, 999)}.</p>" for n in range(1, 9)
    )
    content = (
        f"<h2>The {name} storeroom</h2><p>The {name} storeroom is on floor {rng.randrange(1, 6)} of the Kaunas depot, "
        f"next to bay {rng.randrange(1, 30)}. It is open on working days from 07:15 to 16:45. The key of the {name} "
        f"storeroom hangs in cabinet {rng.randrange(1, 40)} at the gatehouse. The storeroom is looked after by the "
        f"depot's shift lead, and its stock is counted on the first Monday of every month.</p>{shelves}"
    )
    question = (f"What is known about the {name} storeroom: where it is, when it is open, where its key hangs, who "
                f"looks after it, and what each of its shelves holds?")
    return content, question


# ----- the installation -----

def stamp() -> str:
    return f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%S.%fZ}"


class Installation:
    def __init__(self, out: Path) -> None:
        self.compose = shlex.split(os.environ["C"])
        self.psql_command = shlex.split(os.environ["PSQL"])
        self.out = out
        self._lock = threading.Lock()

    def log(self, name: str, entry: dict) -> None:
        with self._lock, (self.out / name).open("a", encoding="utf-8") as lines:
            lines.write(json.dumps({"at": stamp(), "t": round(time.monotonic(), 2), **entry}, ensure_ascii=False) + "\n")

    def psql(self, sql: str) -> list[list[str]]:
        done = subprocess.run([*self.psql_command, sql], capture_output=True, text=True, timeout=120)
        if done.returncode:
            raise RuntimeError(done.stderr.strip()[:300])
        return [line.split("|") for line in done.stdout.splitlines() if line]

    def act(self, *words: str) -> dict:
        """One Compose command against the installation (`kill worker`, `restart postgres`), timed and kept."""
        started = time.monotonic()
        at = stamp()
        done = subprocess.run([*self.compose, *words], capture_output=True, text=True)
        entry = {"command": "docker compose -p wikiverify " + " ".join(words), "sent_at": at, "t_sent": round(started, 2),
                 "took_s": round(time.monotonic() - started, 2), "code": done.returncode,
                 "output": (done.stdout + done.stderr).strip()[-600:]}
        self.log("commands.jsonl", entry)
        print(json.dumps(entry), flush=True)
        return entry

    def snapshot(self) -> dict:
        """Everything saved, counted and hashed: a row's hash per table, the passages per page, the files of the
        attachment store."""
        state = {}
        for table, (key, mutable) in TABLES.items():
            minus = "".join(f" - '{column}'" for column in mutable)
            state[table] = dict(self.psql(f"SELECT {key}, md5((to_jsonb(t){minus})::text) FROM {table} t"))
        state["passages by page"] = {
            page: f"{count} {digest}" for page, count, digest in self.psql(
                "SELECT page_id, count(*), md5(string_agg(id::text || ':' || chunk_index || ':' || md5(content), ',' "
                "ORDER BY id)) FROM page_chunks GROUP BY 1")
        }
        files = subprocess.run(
            [*self.compose, "exec", "-T", "api", "sh", "-c",
             "cd /var/lib/wiki/attachments && find . -type f -exec sha256sum {} +"],
            capture_output=True, text=True, timeout=300)
        state["attachment files"] = {line.split(None, 1)[1]: line.split(None, 1)[0]
                                     for line in files.stdout.splitlines() if line.strip()}
        return state

    def keep(self, name: str, state: dict) -> None:
        (self.out / name).write_text(json.dumps(state), encoding="utf-8")

    def passages_of(self, version: str) -> list[list]:
        return [[int(index), digest] for index, digest in self.psql(
            f"SELECT chunk_index, md5(content) FROM page_chunks WHERE page_version_id = '{version}' ORDER BY 1")]

    def reading(self, page: str, versions: list[str]) -> dict:
        """The page's current version, each version's passages and work rows, read from the database at once."""
        listed = ", ".join(f"'{v}'" for v in versions)
        rows = self.psql(
            f"SELECT 'current', coalesce(current_version_id::text, ''), '', '', '', '' FROM pages WHERE id = '{page}' "
            f"UNION ALL SELECT 'passages', page_version_id::text, count(*)::text, count(DISTINCT chunk_index)::text, '', '' "
            f"FROM page_chunks WHERE page_id = '{page}' AND page_version_id IS NOT NULL GROUP BY 2 "
            f"UNION ALL SELECT 'work', page_version_id::text, state, attempts::text, due_at::text, coalesce(failure, '') "
            f"FROM (SELECT DISTINCT ON (page_version_id) * FROM indexing_work WHERE page_version_id IN ({listed}) "
            f"ORDER BY page_version_id, due_at DESC) w")
        reading = {"current": None, "passages": {}, "positions": {}, "work": {}, "attempts": {}, "due": {}, "failure": {}}
        for kind, version, a, b, c, d in rows:
            if kind == "current":
                reading["current"] = version or None
            elif kind == "passages":
                reading["passages"][version], reading["positions"][version] = int(a), int(b)
            else:
                reading["work"][version], reading["attempts"][version] = a, int(b)
                reading["due"][version], reading["failure"][version] = c, d
        return reading


def sign_in(args, *, timeout: float = 1800.0):
    from evaluation.harness.api import Wiki
    wiki = Wiki(args.url, verify=args.ca_file, timeout=timeout)
    return wiki.sign_in(ADMIN, os.environ["WIKI_EVAL_ADMIN_PASSWORD"])


def wait_current(admin, box: Installation, hub: str, page: str, *, log: str = "indexing.jsonl") -> dict:
    """Wait until the page's newest version is current; a version the content scan holds is approved (and said)."""
    approved, state, started = [], None, time.monotonic()
    while True:
        try:
            status = admin.get(f"/hubs/{hub}/pages/{page}")["index_status"]
        except Exception as failed:  # the API or the database away: read again
            status = {"state": f"unreachable: {type(failed).__name__}", "version_id": None}
        if status["state"] != state:
            state = status["state"]
            box.log(log, {"page": page, "state": state, "seconds": round(time.monotonic() - started, 1), "status": status})
            print(f"  page {page}: {state} after {time.monotonic() - started:.0f} s", flush=True)
        if state == "held":
            entry = next(e for e in admin.get(f"/hubs/{hub}/needs-attention") if e["version_id"] == status["version_id"])
            admin.post(f"/hubs/{hub}/needs-attention/{status['version_id']}/approve")
            approved.append({"version": status["version_id"], "fragments": entry["fragments"]})
            box.log(log, {"page": page, "act": "approved a held version", "fragments": entry["fragments"]})
        elif state in ("done", "failed", "rejected"):
            return {"state": state, "version": status["version_id"], "approved_when_held": approved,
                    "seconds": round(time.monotonic() - started, 1)}
        time.sleep(POLL_SECONDS)


def setup(args, box: Installation) -> None:
    admin = sign_in(args)
    me = admin.get("/auth/me")
    hub = admin.post("/hubs", json={"name": HUB_NAME, "description": "The faults of NFR-04 (ticket N03).",
                                    "hub_administrator_id": me["id"], "policy": "local_only"})["id"]
    state = {"hub": hub, "admin": me["id"], "pages": {}, "questions": {}}
    for key in INDEXING:
        page = admin.post(f"/hubs/{hub}/pages", json={"title": f"Rooms register {key}", "content": facts(int(key), 3)})
        state["pages"][key] = page["id"]
    for key, name in STOREROOMS.items():
        content, question = storeroom(name)
        page = admin.post(f"/hubs/{hub}/pages", json={"title": f"The {name} storeroom", "content": content})
        state["pages"][key], state["questions"][key] = page["id"], question
    state["first versions"] = {key: wait_current(admin, box, hub, page) for key, page in state["pages"].items()}
    admin.acknowledge_notice()
    (box.out / "hub.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(json.dumps({key: (v["state"], len(v["approved_when_held"])) for key, v in state["first versions"].items()}))


def add_pages(args, box: Installation) -> None:
    """The storeroom pages `hub.json` does not hold yet (a fault added after `setup`)."""
    state, admin = hub_state(args), sign_in(args)
    for key, name in STOREROOMS.items():
        if key not in state["pages"]:
            content, question = storeroom(name)
            page = admin.post(f"/hubs/{state['hub']}/pages", json={"title": f"The {name} storeroom", "content": content})
            state["pages"][key], state["questions"][key] = page["id"], question
            state["first versions"][key] = wait_current(admin, box, state["hub"], page["id"])
    (box.out / "hub.json").write_text(json.dumps(state, indent=2), encoding="utf-8")


def hub_state(args) -> dict:
    return json.loads((Path(args.out) / "hub.json").read_text(encoding="utf-8"))


# ----- a fault during indexing -----

def indexing_fault(args, key: str) -> int:
    act, service = INDEXING[key]
    state = hub_state(args)
    box = Installation(Path(args.out) / f"fault-{key}")
    box.out.mkdir(parents=True, exist_ok=True)
    admin = sign_in(args)
    hub, page = state["hub"], state["pages"][key]
    previous = box.psql(f"SELECT current_version_id FROM pages WHERE id = '{page}'")[0][0]
    content = facts(100 + int(key), args.paragraphs)
    saved = admin.patch(f"/hubs/{hub}/pages/{page}", json={"content": content})
    new = saved["index_status"]["version_id"]
    box.log("commands.jsonl", {"act": "second version saved", "page": page, "previous": previous, "new": new,
                               "characters": len(content)})
    samples, stop, fault_at = [], threading.Event(), [None]

    def read() -> None:
        while not stop.is_set():
            sample = {"at": stamp(), "t": round(time.monotonic(), 2),
                      "after_fault": fault_at[0] is not None and time.monotonic() > fault_at[0]}
            try:
                sample |= box.reading(page, [previous, new])
            except Exception as failed:
                sample |= {"unreachable": True, "why": str(failed)[:200]}
            samples.append(sample)
            box.log("timeline.jsonl", sample)
            stop.wait(POLL_SECONDS)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    while not any(s.get("work", {}).get(new) == "indexing" for s in samples):
        time.sleep(1)
    taken = time.monotonic()
    before = box.snapshot()
    box.keep("before.json", before)
    time.sleep(max(0.0, args.into - (time.monotonic() - taken)))
    fault_at[0] = time.monotonic()
    commands = [box.act(act, service)]
    fault_at[0] = time.monotonic()
    if act == "kill":
        time.sleep(30)  # the worker is away for half a minute
        commands.append(box.act("ps", "-a", "--format", "{{.Service}} {{.Status}}", service))
        commands.append(box.act("start", service))
    ended = wait_current(admin, box, hub, page)
    time.sleep(POLL_SECONDS + 1)
    stop.set()
    reader.join()
    after = box.snapshot()
    box.keep("after.json", after)
    faulted = box.passages_of(new)

    clean_page = admin.post(f"/hubs/{hub}/pages", json={"title": f"Rooms register {key}, clean indexing", "content": content})
    clean_end = wait_current(admin, box, hub, clean_page["id"], log="clean.jsonl")
    clean = box.passages_of(clean_end["version"])
    result = {
        "fault": key, "act": f"{act} {service}", "when": "during the indexing of the page's second version",
        "page": page, "previous_version": previous, "new_version": new, "commands": commands,
        "seconds_into_the_indexing": round(fault_at[0] - taken, 1), "end": ended, "clean": clean_end,
        "previous_stays_current": stayed_current(samples, previous, new),
        "no_data_lost": lost(before, after, leave_out={"passages by page": {page}}),
        "no_duplicate_passages": passages_verdict(faulted, clean),
        "work_rows": box.psql(f"SELECT id, page_version_id, state, attempts, due_at, coalesce(failure, ''), approved "
                              f"FROM indexing_work WHERE page_version_id IN ('{previous}', '{new}') ORDER BY due_at"),
    }
    (box.out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("commands",)}, indent=2))
    return 0


# ----- a fault during a question -----

def record_of(box: Installation, question: str) -> dict | None:
    rows = box.psql(
        "SELECT (to_jsonb(r) - 'found' - 'given_as' - 'reranking_scores' - 'quotes')::text FROM question_records r "
        f"WHERE question = $q${question}$q$ ORDER BY asked_at DESC LIMIT 1")
    return json.loads("|".join(rows[0])) if rows else None


def wait_working(args, box: Installation, name: str = "commands.jsonl") -> float:
    """Seconds until the API answers a signed-in read again."""
    started = time.monotonic()
    while True:
        try:
            sign_in(args, timeout=20).get("/auth/me")
            waited = round(time.monotonic() - started, 1)
            box.log(name, {"act": "the API answers a signed-in read again", "after_s": waited})
            return waited
        except Exception:
            time.sleep(2)


def ask(admin, hub: str, question: str, box: Installation, on_event=None, session: str | None = None) -> dict:
    """The question asked as the client does, every event kept with its time; what the client saw."""
    seen = {"question": question, "events": [], "status": None, "exception": None}
    try:
        chat = session or admin.post("/chat/sessions", json={"hub_id": hub})["id"]
        seen["session"] = chat
        seen["sent_at"], sent = stamp(), time.monotonic()
        with admin.ask(chat, question) as response:
            seen["status"] = response.status_code
            seen["response_began_s"] = round(time.monotonic() - sent, 2)
            if on_event:
                on_event({"type": "response"})
            if response.status_code != 200:
                seen["body"] = response.read().decode(errors="replace")[:1000]
            else:
                for line in response.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line.removeprefix("data: "))
                    event["s"] = round(time.monotonic() - sent, 2)
                    box.log("stream.jsonl", event)
                    seen["events"].append(event)
                    if on_event:
                        on_event(event)
    except Exception as failed:
        seen["exception"] = f"{type(failed).__name__}: {failed}"[:300]
    seen["ended_s"] = round(time.monotonic() - sent, 2) if "sent_at" in seen else None
    return seen


def question_fault(args, key: str) -> int:
    act, service, when = QUESTION[key]
    state = hub_state(args)
    box = Installation(Path(args.out) / f"fault-{key}")
    box.out.mkdir(parents=True, exist_ok=True)
    admin = sign_in(args)
    hub, question = state["hub"], state["questions"][key]
    before = box.snapshot()
    box.keep("before.json", before)
    commands, fired, done = [], threading.Event(), threading.Event()

    def fault() -> None:
        commands.append(box.act(act, service))
        done.set()

    def on_event(event: dict) -> None:
        if fired.is_set():
            return
        if when == "stream" and event["type"] not in ("response",):
            fired.set()
            threading.Thread(target=fault, daemon=True).start()
        elif when != "stream" and event["type"] == "response":
            fired.set()
            threading.Timer(when, fault).start()

    asked = time.monotonic()
    seen = ask(admin, hub, question, box, on_event)
    if not fired.is_set():
        print("the fault's moment never came: the question ended first", flush=True)
    else:
        done.wait()
    if act == "pause":
        time.sleep(max(0.0, PAUSED_AT_LEAST_S - (time.monotonic() - asked)))
        commands.append(box.act("unpause", service))
    seen["fault_sent_s"] = round(commands[0]["t_sent"] - asked, 2) if commands else None
    (box.out / "client-saw.json").write_text(json.dumps(seen, indent=2, ensure_ascii=False), encoding="utf-8")
    back = wait_working(args, box)
    time.sleep(5)
    return question_result(args, box, key, f"{act} {service}", when, seen, before, commands, back)


def question_result(args, box, key, act, when, seen, before, commands, back) -> int:
    record = record_of(box, seen["question"])
    after = box.snapshot()
    box.keep("after.json", after)
    session = seen.get("session") or (record or {}).get("session_id")
    messages = box.psql(f"SELECT role, left(content, 200), grounded::text FROM chat_messages WHERE session_id = '{session}' "
                        "ORDER BY created_at") if session else []
    events = box.psql("SELECT event_type, outcome, occurred_at, details::text FROM security_events "
                      f"WHERE occurred_at >= '{seen.get('sent_at') or stamp()}' ORDER BY id")
    verdict = question_verdict(seen, record)
    kinds = [e["type"] for e in seen["events"]]
    result = {
        "fault": key, "act": act,
        "when": "after the stream began" if when == "stream" else f"{when} s after the response began, before the first words",
        "question": seen["question"], "commands": commands, "api_back_after_s": back,
        "client": {"status": seen["status"], "exception": seen["exception"], "ended_s": seen.get("ended_s"),
                   "web_client": seen.get("web_client"),
                   "fault_sent_s": seen.get("fault_sent_s"),
                   "events": {kind: kinds.count(kind) for kind in dict.fromkeys(kinds)},
                   "last_events": [e for e in seen["events"] if e["type"] != "token"][-3:]},
        **verdict, "record": record, "chat_messages": messages, "security_events_since_the_question": events,
        "no_data_lost": lost(before, after),
    }
    (box.out / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "commands"}, indent=2, ensure_ascii=False))
    return 0


def browser_fault(args, key: str) -> int:
    """Fault 7 with the question asked in the web client (frontend/e2e/fault.e2e.ts): the installed Chrome signs in,
    asks, the provider is paused, and what the chat shows is read and photographed."""
    act, service, when = QUESTION[key]
    state = hub_state(args)
    box = Installation((Path(args.out) / f"fault-{key}").resolve())
    box.out.mkdir(parents=True, exist_ok=True)
    question = state["questions"][key]
    before = box.snapshot()
    box.keep("before.json", before)
    given = {"email": ADMIN, "password": os.environ["WIKI_EVAL_ADMIN_PASSWORD"], "hub_id": state["hub"],
             "question": question, "after_ms": int(when * 1000), "after_text": None,
             "paused_at_least_ms": PAUSED_AT_LEAST_S * 1000, "end_wait_ms": None if act == "pause" else 240_000,
             "fault": [*box.compose, act, service], "undo": [*box.compose, "unpause", service] if act == "pause" else None,
             "cwd": str(REPOSITORY), "screenshot": str(box.out / "web-client.png"), "output": str(box.out / "web-client.json")}
    handed = box.out / ".input.json"
    handed.write_text(json.dumps(given), encoding="utf-8")
    handed.chmod(0o600)
    sent_at, asked = stamp(), time.monotonic()
    try:
        run = subprocess.run(["npx", "playwright", "test", "-c", "e2e/fault.config.ts"], cwd=REPOSITORY / "frontend",
                             env=os.environ | {"WIKI_FAULT_INPUT": str(handed), "WIKI_E2E_URL": args.site},
                             capture_output=True, text=True)
    finally:
        handed.unlink()
    (box.out / "playwright.log").write_text(run.stdout + run.stderr, encoding="utf-8")
    box.act("unpause", service) if "paused" in subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Status}}", "wikiverify-ollama-1"], capture_output=True, text=True).stdout else None
    shown = json.loads((box.out / "web-client.json").read_text(encoding="utf-8")) if (box.out / "web-client.json").exists() else {}
    box.log("commands.jsonl", {"web client": shown, "playwright_code": run.returncode})
    back = wait_working(args, box)
    time.sleep(5)
    banner = shown.get("banner")
    seen = {"question": question, "sent_at": sent_at, "status": shown.get("response_status"), "exception": None,
            "web_client": {k: shown.get(k) for k in ("ended", "ended_after_ms", "question_box_enabled", "banner", "chat_text")},
            "events": [{"type": "error", "content": banner}] if banner else [], "ended_s": round(time.monotonic() - asked, 1),
            "fault_sent_s": shown.get("fault_after_ms", 0) / 1000}
    return question_result(args, box, key, f"{act} {service} (web client)", when, seen, before, shown.get("commands", []), back)


def check(args, number: str) -> int:
    """A plain question about shelf `number` of the check page: is a question answered?"""
    state = hub_state(args)
    box = Installation(Path(args.out) / "checks")
    box.out.mkdir(parents=True, exist_ok=True)
    admin = sign_in(args, timeout=3600.0)
    question = f"What does shelf {number} of the Halvick storeroom hold, and in which crate?"
    seen = ask(admin, state["hub"], question, box)
    record = record_of(box, question)
    kinds = [e["type"] for e in seen["events"]]
    result = {"question": question, "status": seen["status"], "exception": seen["exception"], "ended_s": seen["ended_s"],
              "first_event_s": seen["events"][0]["s"] if seen["events"] else None,
              "events": {kind: kinds.count(kind) for kind in dict.fromkeys(kinds)},
              "shown": [e for e in seen["events"] if e["type"] != "token"],
              "record": record and {k: record[k] for k in ("end", "reason", "model", "total_ms", "search_ms", "first_words_ms")}}
    box.log("checks.jsonl", result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if record and record["end"] == "answered" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--ca-file", required=True)
    parser.add_argument("--url", default="https://localhost/api")
    parser.add_argument("--site", default="https://localhost")
    parser.add_argument("--paragraphs", type=int, default=420, help="the size of the second version of an indexing fault's page")
    parser.add_argument("--into", type=float, default=20.0, help="seconds into the indexing at which the fault is made")
    parser.add_argument("what", choices=["setup", "pages", "fault", "browser", "check"])
    parser.add_argument("key", nargs="?")
    args = parser.parse_args()
    Path(args.out).mkdir(parents=True, exist_ok=True)
    if args.what == "setup":
        setup(args, Installation(Path(args.out)))
        return 0
    if args.what == "pages":
        add_pages(args, Installation(Path(args.out)))
        return 0
    if args.what == "check":
        return check(args, args.key or "1")
    if args.what == "browser":
        return browser_fault(args, args.key or "7b")
    return indexing_fault(args, args.key) if args.key in INDEXING else question_fault(args, args.key)


if __name__ == "__main__":
    raise SystemExit(main())
