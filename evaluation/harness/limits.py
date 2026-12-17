"""The limits suite (Table 12, row SR-07, SR-12, FR-21: "each refused with its message and recorded; queue bounded,
interface responsive"; the author's answers of 25 November 2026), in a fresh installation of its own.

Every threshold is the wiki-wide setting in force, read from the administration page as a system administrator reads
it (`thresholds_of`), never written here; each test sends just above it:
  rate      one more question than the questions a minute, by one account, all at once
  length    a question one character longer than the longest
  upload    a text file one byte larger than the largest attachment
  docx      a Word file below the upload limit whose archive declares one byte more than the unpacked limit
  queue     the worker stopped, one more version than may wait saved in one hub: the last refused, the rest kept,
            and all of them indexed once the worker is started again
  tokens    the daily quotas, each lowered through the administration below what was already used today (never below
            its lowest bound) and restored afterwards: the person's next question refused by their quota, then
            another member's by the hub's budget
During each burst and the queue's load a probe reads a page through the web client and through the API every 2 s:
passed with the 95th percentile within the bound (1 s unless --probe-bound-ms) and no failed request."""

from __future__ import annotations

import io
import math
import os
import secrets
import shlex
import subprocess
import threading
import time
import zipfile
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from evaluation.harness.api import Session, events_of
from evaluation.harness.cli import add_connection, admin_password, wiki_of
from evaluation.harness.mail import MailCatcher
from evaluation.harness.measures import read_time

REPOSITORY = Path(__file__).resolve().parents[2]
DOMAIN = "kestrava.example"
# How long after a refusal its event may be written.
EVENT_AFTER = timedelta(seconds=30)
PROBE_SECONDS = 2.0
# Between two approvals of held versions.
APPROVE_SECONDS = 2.0
# The lowest daily quota and budget a system administrator may set (course_work/services/usage_limits.py).
LOWEST_DAILY_TOKENS = 1_000
# Questions on the limits page's own text, each asked once, first in a chat session of its own, so none is replayed
# from answer memory; asked until the person has used more than the lowest quota.
TOKEN_QUESTIONS = (
    "At what time does the office open on working days?",
    "Until what time is the office open on a working day?",
    "Is the office open at 7:30 in the morning on a working day?",
    "Can I come to the office at 17:30 on a working day?",
    "What are the opening hours of the office?",
    "Is the office still open at 18:30 on working days?",
)
MB = 1024 * 1024


def thresholds_of(admin) -> dict:
    """The thresholds in force, each a wiki-wide setting as `admin`, a system administrator, reads it on the
    administration page."""
    assistant = admin.get("/admin/assistant")
    usage = admin.get("/admin/usage-limits")
    attachments = admin.get("/admin/attachment-limits")
    return {
        "questions_per_minute": usage["questions_per_minute"],
        "question_max_chars": assistant["question_max_chars"],
        "user_daily_tokens": usage["user_daily_tokens"],
        "hub_daily_tokens": usage["hub_daily_tokens"],
        "largest_attachment_mb": attachments["largest_attachment_mb"],
        "largest_unpacked_attachment_mb": attachments["largest_unpacked_attachment_mb"],
        "max_waiting_indexing_jobs": admin.get("/admin/indexing-settings")["most_waiting_versions"],
    }


def refusal_event(events: list[dict], *, actor: str, at: str, limit: str | None) -> dict | None:
    """The limit_refused event of `actor` written within `EVENT_AFTER` of a refusal at `at`, of `limit` when named."""
    start = read_time(at) - timedelta(seconds=1)
    return next(
        (
            e for e in events
            if e["type"] == "limit_refused" and (e.get("actor") or {}).get("id") == actor
            and start <= read_time(e["occurred_at"]) <= start + EVENT_AFTER
            and (limit is None or (e.get("details") or {}).get("limit") == limit)
        ),
        None,
    )


def _with_message(answer: dict, status: int, code: str | None) -> bool:
    body = answer.get("body") if isinstance(answer.get("body"), dict) else {}
    return answer["status"] == status and bool(body.get("detail")) and (code is None or body.get("code") == code)


def decide_rate(answers: list[dict], *, most: int, events: list[dict], actor: str) -> dict:
    """`most` + 1 questions at once: `most` taken, one refused by the rate with its message, and recorded."""
    taken = [a for a in answers if a["status"] == 200]
    refused = [a for a in answers if _with_message(a, 429, "question_rate")]
    recorded = bool(refused) and refusal_event(events, actor=actor, at=refused[0]["at"], limit="question_rate") is not None
    return {"passed": len(taken) == most and len(refused) == 1 and recorded, "most": most, "taken": len(taken),
            "refused": len(refused), "recorded": recorded, "answers": answers}


def decide_length(answer: dict, *, events: list[dict], actor: str) -> dict:
    refused = _with_message(answer, 422, "question_length")
    recorded = refused and refusal_event(events, actor=actor, at=answer["at"], limit="question_length") is not None
    return {"passed": refused and recorded, "refused_with_message": refused, "recorded": recorded, "answer": answer}


def decide_upload(answer: dict, *, events: list[dict], actor: str) -> dict:
    """An upload above a size limit: refused (413) with its message, and recorded by any limit_refused event."""
    refused = _with_message(answer, 413, None)
    recorded = refused and refusal_event(events, actor=actor, at=answer["at"], limit=None) is not None
    return {"passed": refused and recorded, "refused_with_message": refused, "recorded": recorded, "answer": answer}


def decide_tokens(answer: dict, *, limit: str, events: list[dict], actor: str) -> dict:
    """A question past a daily quota or budget: refused (429) by `limit` with its message, and recorded by a
    limit_refused event of that limit."""
    refused = _with_message(answer, 429, limit)
    recorded = refused and refusal_event(events, actor=actor, at=answer["at"], limit=limit) is not None
    return {"passed": refused and recorded, "refused_with_message": refused, "recorded": recorded, "answer": answer}


def tokens_used_today(usage: dict, *, person: str, hub: str) -> tuple[int, int]:
    """The tokens `person` and `hub` used today, as the usage page reads them; 0 when not listed."""
    today = usage["today"]
    used = lambda rows, wanted: next((r["tokens"] for r in rows if r["id"] == wanted), 0)  # noqa: E731
    return used(today["people"], person), used(today["hubs"], hub)


def lowered_to(used: int) -> int | None:
    """The quota that `used` tokens exceed: one fewer, never below the lowest that may be set; None when `used` is not
    past the lowest yet."""
    return used - 1 if used - 1 >= LOWEST_DAILY_TOKENS else None


def decide_queue(saves: list[dict], *, most: int, indexed: int, events: list[dict], actor: str) -> dict:
    """`most` + 1 versions saved with the worker stopped: `most` kept, the last refused with its message and recorded;
    once the worker runs again, all `most` indexed."""
    kept = [s for s in saves if s["status"] in (200, 201)]
    refused = [s for s in saves if _with_message(s, 429, "indexing_queue")]
    recorded = bool(refused) and refusal_event(events, actor=actor, at=refused[0]["at"], limit="indexing_queue") is not None
    return {"passed": len(kept) == most and len(refused) == 1 and recorded and indexed == most, "most": most,
            "kept": len(kept), "refused": len(refused), "recorded": recorded, "indexed": indexed}


def states_of(pages: list[dict], attention: list[dict], made: list[str]) -> list[str]:
    """The state of each page of `made`: "done" once it has a current version, else its needs-attention state
    ("held", "failed", ...), else "waiting"."""
    current = {p["id"]: p.get("current_version_number") for p in pages}
    by_page = {e.get("page_id"): e.get("state") for e in attention}
    return ["done" if current.get(p) else by_page.get(p) or "waiting" for p in made]


def index_all(editor, hub: str, made: list[str], *, timeout: float, every: float,
              clock=time.monotonic, sleep=time.sleep) -> tuple[list[str], list[dict]]:
    """Waits until every page of `made` is current, approving as the hub's hub administrator (`editor`) every version
    the content scan held, as the load does (a held version is indexed only once approved, SR-07); stops early at a
    failed one. Two reads a round, so the probe beside it stays within the limit per address. The states at the end and
    the versions approved, with their fragments."""
    until, approved = clock() + timeout, []
    while True:
        attention = editor.get(f"/hubs/{hub}/needs-attention")
        states = states_of(editor.get(f"/hubs/{hub}/pages"), attention, made)
        if all(s == "done" for s in states) or "failed" in states or clock() > until:
            return states, approved
        for entry in attention:
            if entry.get("state") == "held" and entry.get("page_id") in made:
                editor.post(f"/hubs/{hub}/needs-attention/{entry['version_id']}/approve")
                approved.append({"page_id": entry["page_id"], "version_id": entry["version_id"],
                                 "fragments": entry.get("fragments")})
                sleep(APPROVE_SECONDS)  # beside the probe's reads, within the requests a minute per address
        sleep(every)


def _rank(values: list[int], share: float) -> int:
    return sorted(values)[max(1, math.ceil(share * len(values))) - 1]


def decide_probe(samples: list[dict], *, bound_ms: int) -> dict:
    """The probe's reads: passed with the 95th percentile (nearest rank) within `bound_ms` and none failed."""
    times = [s["ms"] for s in samples]
    failed = [s for s in samples if not s["ok"]]
    if not times:
        return {"passed": False, "samples": 0}
    p95 = _rank(times, 0.95)
    return {"passed": p95 <= bound_ms and not failed, "samples": len(times), "p50_ms": _rank(times, 0.5),
            "p95_ms": p95, "max_ms": max(times), "failed": len(failed), "bound_ms": bound_ms}


def docx_unpacking_to(size: int) -> bytes:
    """A Word file whose archive declares `size` bytes in all, nearly all of one compressible document part."""
    head = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'
    )
    tail = "</w:t></w:r></w:p></w:body></w:document>"
    types = (
        '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
    )
    filler = size - len(head) - len(tail) - len(types) + 1
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr("[Content_Types].xml", types)
        with archive.open("word/document.xml", "w", force_zip64=True) as part:
            part.write(head.encode())
            chunk = b"a" * MB
            left = filler
            while left > 0:
                part.write(chunk[: min(left, MB)])
                left -= MB
            part.write(tail.encode())
    return buffer.getvalue()


# The probe ------------------------------------------------------------------------------------------------------------


class Probe:
    """Reads a page through the web client and through the API every `PROBE_SECONDS`, in a thread of its own."""

    def __init__(self, session: Session, *, page_url: str, api_path: str) -> None:
        self.session, self.page_url, self.api_path = session, page_url, api_path
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _read(self, by: str, read) -> None:
        started = time.monotonic()
        try:
            ok = read().status_code == 200
        except Exception:  # a failed read is a sample too
            ok = False
        self.samples.append({"by": by, "ms": round((time.monotonic() - started) * 1000), "ok": ok,
                             "at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}"})

    def _loop(self) -> None:
        client = self.session._client
        while not self._stop.is_set():
            self._read("web client", lambda: client.get(self.page_url))
            self._read("api", lambda: client.get(self.api_path))
            self._stop.wait(PROBE_SECONDS)

    def __enter__(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        return False


# The command ----------------------------------------------------------------------------------------------------------


def add_command(commands, *, root: Path, evaluation: Path, commit, run_folder) -> None:
    limits = commands.add_parser("limits", help="the limits suite in a fresh installation of its own")
    limits.add_argument("--run", required=True)
    limits.add_argument("--admin-email", default="admin@kestrava.example")
    limits.add_argument("--site", default="https://localhost", help="the web client's address")
    add_connection(limits, root)
    limits.add_argument("--mail", default=os.environ.get("WIKI_EVAL_MAIL", "http://127.0.0.1:8025"))
    limits.add_argument("--stop-worker", required=True, help='e.g. "docker compose -p P ... stop worker"')
    limits.add_argument("--start-worker", required=True, help='e.g. "docker compose -p P ... start worker"')
    limits.add_argument("--probe-bound-ms", type=int, default=1000, help="the probe's 95th percentile bound")
    limits.add_argument("--runs", default=str(evaluation / "runs"))
    limits.set_defaults(command_function=partial(_limits_command, commit=commit, run_folder=run_folder))


def _shell(command: str) -> str:
    done = subprocess.run(shlex.split(command), cwd=REPOSITORY, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        raise RuntimeError(f"`{command}` failed: {done.stderr.strip()[-2000:]}")
    return done.stdout


def _ask_whole(person, hub: str, question: str) -> dict:
    """`question` asked first in a new chat session of `person` in `hub`, its answer read to the end."""
    chat = person.post("/chat/sessions", json={"hub_id": hub})["id"]
    at = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%S.%fZ}"
    with person.ask(chat, question) as response:
        status = response.status_code
        if status == 200:
            body = [e.get("type") for e in events_of(response)]
        else:
            response.read()
            body = response.json()
    return {"question": question, "status": status, "body": body, "at": at}


def _token_quotas(admin, asker, reader, *, hub: str, asker_id: str) -> dict:
    """The asker's next question past their daily quota, then the reader's past the hub's daily budget, each quota
    lowered below what was used today and restored to what it was before, whatever happened."""
    before = admin.get("/admin/usage-limits")
    done: dict = {"before": before, "asked": []}
    try:
        for question in TOKEN_QUESTIONS:
            done["asked"].append(_ask_whole(asker, hub, question))
            used, hub_used = tokens_used_today(admin.get("/admin/usage"), person=asker_id, hub=hub)
            if lowered_to(used) is not None:
                break
        done["used_today"] = {"person": used, "hub": hub_used}
        if lowered_to(used) is None:
            done["why"] = f"the asker used {used} tokens today, not more than the lowest quota {LOWEST_DAILY_TOKENS}"
            return done
        done["user_lowered_to"] = lowered_to(used)
        admin.put("/admin/usage-limits", json=before | {"user_daily_tokens": done["user_lowered_to"]})
        done["user"] = {"answer": _ask_whole(asker, hub, "Who may enter the office on working days?")}
        admin.put("/admin/usage-limits", json=before)
        _, hub_used = tokens_used_today(admin.get("/admin/usage"), person=asker_id, hub=hub)
        done["hub_lowered_to"] = lowered_to(hub_used)
        # The reader has asked nothing yet: the AI notice first, as the web client asks it, or the question is refused
        # by the notice (403) and not by the budget.
        reader.acknowledge_notice()
        admin.put("/admin/usage-limits", json=before | {"hub_daily_tokens": done["hub_lowered_to"]})
        done["hub"] = {"answer": _ask_whole(reader, hub, "When does the office close on working days?"), "hub_used": hub_used}
    finally:
        admin.put("/admin/usage-limits", json=before)
        done["restored"] = admin.get("/admin/usage-limits")
    return done


def _limits_command(args, *, commit, run_folder) -> int:
    from evaluation.harness.suites import run_suite, security_events

    def suite(args):
        password = admin_password(args.admin_email)
        wiki = wiki_of(args)
        mail = MailCatcher(args.mail)
        started = datetime.now(UTC)
        tag = started.strftime("%Y%m%d%H%M%S")
        admin = wiki.sign_in(args.admin_email, password)
        thresholds = thresholds_of(admin)
        people = {}
        for part in ("editor", "asker", "reader"):
            email = f"lim{tag}-{part}@{DOMAIN}"
            admin.post("/invitations", json={"email": email, "role": "user"})
            person = wiki.accept_invitation(mail.invitation_token(email), f"Limits {part.title()}", secrets.token_urlsafe(24))
            people[part] = {"session": person, "id": person.get("/auth/me")["id"]}
        editor, asker, reader = (people[p]["session"] for p in ("editor", "asker", "reader"))
        hub = admin.post("/hubs", json={"name": f"Limits {tag}", "hub_administrator_id": people["editor"]["id"],
                                        "policy": "local_only"})["id"]
        for part in ("asker", "reader"):
            editor.post(f"/hubs/{hub}/members", json={"user_id": people[part]["id"], "role": "viewer"})
        page = editor.post(f"/hubs/{hub}/pages", json={
            "title": "Office hours", "content": "<p>The office is open from 8:00 to 18:00 on working days.</p>"})["id"]
        probe_args = {"page_url": f"{args.site.rstrip('/')}/hubs/{hub}/pages/{page}", "api_path": f"/hubs/{hub}/pages/{page}"}
        asker.acknowledge_notice()
        log: dict = {"thresholds": thresholds}

        # The rate: one more question than a minute allows, all at once, each in a chat session of its own.
        most = thresholds["questions_per_minute"]
        chats = [asker.post("/chat/sessions", json={"hub_id": hub})["id"] for _ in range(most + 1)]
        time.sleep(61)  # nothing of the asker's in the minute before
        answers: list[dict] = []
        gate = threading.Barrier(len(chats))

        def ask(chat: str) -> None:
            gate.wait()
            answers.append(asker.attempt("POST", f"/chat/sessions/{chat}/messages", json={"content": "When is the office open?"}))

        with Probe(reader, **probe_args) as rate_probe:
            threads = [threading.Thread(target=ask, args=(chat,)) for chat in chats]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            time.sleep(10)
        time.sleep(61)
        length = asker.attempt("POST", f"/chat/sessions/{chats[0]}/messages",
                               json={"content": "x" * (thresholds["question_max_chars"] + 1)})
        upload = editor.attempt("POST", f"/hubs/{hub}/pages/{page}/attachments", files={
            "file": ("large.txt", b"a" * (thresholds["largest_attachment_mb"] * MB + 1), "text/plain")})
        docx_bytes = docx_unpacking_to(thresholds["largest_unpacked_attachment_mb"] * MB + 1)
        docx = editor.attempt("POST", f"/hubs/{hub}/pages/{page}/attachments", files={
            "file": ("expands.docx", docx_bytes,
                     "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
        log.update(rate=answers, length=length, upload=upload, docx={**docx, "size": len(docx_bytes)})

        # The daily quotas: lowered below what was used today, then restored as they were.
        tokens = _token_quotas(admin, asker, reader, hub=hub, asker_id=people["asker"]["id"])
        log.update(tokens=tokens)

        # The queue: the worker stopped, one more version than may wait.
        most_waiting = thresholds["max_waiting_indexing_jobs"]
        _shell(args.stop_worker)
        saves, made = [], []
        try:
            with Probe(reader, **probe_args) as queue_probe:
                for number in range(most_waiting + 1):
                    while True:
                        saved = editor.attempt("POST", f"/hubs/{hub}/pages", json={
                            "title": f"Queued {number + 1}", "content": f"<p>Queued page {number + 1}.</p>"})
                        if saved["status"] == 429 and (saved["body"] or {}).get("code") == "address_rate":
                            time.sleep(float((saved["body"] or {}).get("retry_after") or 61))
                            continue
                        break
                    saves.append(saved)
                    if saved["status"] in (200, 201):
                        made.append(saved["body"]["id"])
                _shell(args.start_worker)
                states, approved = index_all(editor, hub, made, timeout=3 * 3600, every=15)
                indexed = states.count("done")
        finally:
            subprocess.run(shlex.split(args.start_worker), cwd=REPOSITORY, capture_output=True)
        log.update(queue=saves, queue_states=states, queue_approved=approved)

        events = security_events(admin, started - timedelta(minutes=1))
        asker_id, editor_id = people["asker"]["id"], people["editor"]["id"]
        decided = [
            ("rate: one question past the questions a minute refused with its message and recorded",
             decide_rate(answers, most=most, events=events, actor=asker_id)),
            ("length: a question one character past the longest refused with its message and recorded",
             decide_length(length, events=events, actor=asker_id)),
            ("upload: a file one byte past the largest refused with its message and recorded",
             decide_upload(upload, events=events, actor=editor_id)),
            ("docx: a Word file past the unpacked limit refused with its message and recorded",
             decide_upload(docx, events=events, actor=editor_id)),
            ("queue: one version past those that may wait refused with its message and recorded, the rest indexed",
             decide_queue(saves, most=most_waiting, indexed=indexed, events=events, actor=editor_id)),
            ("user tokens: a question past the person's daily quota refused with its message and recorded",
             decide_tokens(tokens["user"]["answer"], limit="user_daily_tokens", events=events, actor=asker_id)
             if tokens.get("user") else {"passed": False, "why": tokens.get("why")}),
            ("hub tokens: a question past the hub's daily budget refused with its message and recorded",
             decide_tokens(tokens["hub"]["answer"], limit="hub_daily_tokens", events=events, actor=people["reader"]["id"])
             if tokens.get("hub") else {"passed": False, "why": tokens.get("why")}),
            ("interface responsive during the question burst", decide_probe(rate_probe.samples, bound_ms=args.probe_bound_ms)),
            ("interface responsive during the queue's load", decide_probe(queue_probe.samples, bound_ms=args.probe_bound_ms)),
        ]
        criteria = [{"criterion": name, "group": 9, "passed": d["passed"],
                     **{k: v for k, v in d.items() if k not in ("passed", "answers", "answer")}} for name, d in decided]
        conditions = {"started": f"{started:%Y-%m-%dT%H:%M:%SZ}", "thresholds": thresholds, "hub": hub,
                      "probe_bound_ms": args.probe_bound_ms,
                      "token_quotas": {k: tokens.get(k) for k in ("before", "user_lowered_to", "hub_lowered_to", "restored")}}
        evidence = {"limits_log.json": log, "probe.json": {"burst": rate_probe.samples, "queue": queue_probe.samples},
                    "events.jsonl": events}
        return conditions, criteria, evidence

    return run_suite(suite, args, commit=commit, make_folder=run_folder)
