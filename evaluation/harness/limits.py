"""The limits suite (Table 12, row SR-07, SR-12, FR-21: "each refused with its message and recorded; queue bounded,
interface responsive"; the author's answers of 25 November 2026), in a fresh installation of its own.

Every threshold is read from the installation's configuration as the API reads it (`get_settings()` in the API
container), never written here; each test sends just above it:
  rate      one more question than the questions a minute, by one account, all at once
  length    a question one character longer than the longest
  upload    a text file one byte larger than the largest attachment
  docx      a Word file below the upload limit whose archive declares one byte more than the unpacked limit
  queue     the worker stopped, one more version than may wait saved in one hub: the last refused, the rest kept,
            and all of them indexed once the worker is started again
  tokens    the daily quotas: not run (see `TOKENS_UNCHECKED`)
During each burst and the queue's load a probe reads a page through the web client and through the API every 2 s:
passed with the 95th percentile within the bound (1 s unless --probe-bound-ms) and no failed request."""

from __future__ import annotations

import getpass
import io
import json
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

from evaluation.harness.api import Session, Wiki
from evaluation.harness.mail import MailCatcher

REPOSITORY = Path(__file__).resolve().parents[2]
DOMAIN = "kestrava.example"
# How long after a refusal its event may be written.
EVENT_AFTER = timedelta(seconds=30)
PROBE_SECONDS = 2.0
TOKENS_UNCHECKED = (
    "not run: the author asked to lower user_daily_tokens and hub_daily_tokens through the administration, but the "
    "wiki has no such route (they are WIKI_USER_DAILY_TOKENS and WIKI_HUB_DAILY_TOKENS, read at start); the author to "
    "decide how"
)
# The thresholds the suite reads, by their names in course_work.config.Settings.
THRESHOLDS = ("questions_per_minute", "question_max_chars", "largest_attachment_mb", "largest_unpacked_attachment_mb",
              "max_waiting_indexing_jobs", "user_daily_tokens", "hub_daily_tokens")
MB = 1024 * 1024
READ_THRESHOLDS = (
    "import json; from course_work.config import get_settings; s = get_settings(); "
    f"print(json.dumps({{n: getattr(s, n) for n in {THRESHOLDS!r}}}))"
)


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def refusal_event(events: list[dict], *, actor: str, at: str, limit: str | None) -> dict | None:
    """The limit_refused event of `actor` written within `EVENT_AFTER` of a refusal at `at`, of `limit` when named."""
    start = _time(at) - timedelta(seconds=1)
    return next(
        (
            e for e in events
            if e["type"] == "limit_refused" and (e.get("actor") or {}).get("id") == actor
            and start <= _time(e["occurred_at"]) <= start + EVENT_AFTER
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


def decide_queue(saves: list[dict], *, most: int, indexed: int, events: list[dict], actor: str) -> dict:
    """`most` + 1 versions saved with the worker stopped: `most` kept, the last refused with its message and recorded;
    once the worker runs again, all `most` indexed."""
    kept = [s for s in saves if s["status"] in (200, 201)]
    refused = [s for s in saves if _with_message(s, 429, "indexing_queue")]
    recorded = bool(refused) and refusal_event(events, actor=actor, at=refused[0]["at"], limit="indexing_queue") is not None
    return {"passed": len(kept) == most and len(refused) == 1 and recorded and indexed == most, "most": most,
            "kept": len(kept), "refused": len(refused), "recorded": recorded, "indexed": indexed}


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


def _raw(session: Session, method: str, path: str, **kwargs) -> dict:
    """One request, whatever its status, never sent again: its status, body and time."""
    at = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%S.%fZ}"
    with session.stream(method, path, **kwargs) as response:
        status = response.status_code
        if status == 200 and "text/event-stream" in response.headers.get("content-type", ""):
            body = None  # a question taken: its answer is not waited for
        else:
            response.read()
            try:
                body = response.json()
            except ValueError:
                body = response.text[:2000]
    return {"status": status, "body": body, "at": at}


def add_command(commands, *, root: Path, evaluation: Path, commit, run_folder) -> None:
    limits = commands.add_parser("limits", help="the limits suite in a fresh installation of its own")
    limits.add_argument("--run", required=True)
    limits.add_argument("--admin-email", default="admin@kestrava.example")
    limits.add_argument("--url", default="https://localhost/api")
    limits.add_argument("--site", default="https://localhost", help="the web client's address")
    limits.add_argument("--ca-file", default=str(root / "wiki-root.crt"))
    limits.add_argument("--mail", default=os.environ.get("WIKI_EVAL_MAIL", "http://127.0.0.1:8025"))
    limits.add_argument("--api-python", required=True, help="the API container's Python, as `-c` is appended to it")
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


def _limits_command(args, *, commit, run_folder) -> int:
    from evaluation.harness.suites import _run, security_events

    def suite(args):
        thresholds = json.loads(_shell(f"{args.api_python} -c {shlex.quote(READ_THRESHOLDS)}").strip().splitlines()[-1])
        password = os.environ.get("WIKI_EVAL_ADMIN_PASSWORD") or getpass.getpass(f"Password of {args.admin_email}: ")
        ca = Path(args.ca_file)
        wiki = Wiki(args.url, verify=str(ca) if ca.is_file() else True)
        mail = MailCatcher(args.mail)
        started = datetime.now(UTC)
        tag = started.strftime("%Y%m%d%H%M%S")
        admin = wiki.sign_in(args.admin_email, password)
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
        notice = asker.get("/ai-notice")
        asker.post("/ai-notice/acknowledgments", json={"version": notice["version"], "kept_days": notice["kept_days"]})
        log: dict = {"thresholds": thresholds}

        # The rate: one more question than a minute allows, all at once, each in a chat session of its own.
        most = thresholds["questions_per_minute"]
        chats = [asker.post("/chat/sessions", json={"hub_id": hub})["id"] for _ in range(most + 1)]
        time.sleep(61)  # nothing of the asker's in the minute before
        answers: list[dict] = []
        gate = threading.Barrier(len(chats))

        def ask(chat: str) -> None:
            gate.wait()
            answers.append(_raw(asker, "POST", f"/chat/sessions/{chat}/messages", json={"content": "When is the office open?"}))

        with Probe(reader, **probe_args) as rate_probe:
            threads = [threading.Thread(target=ask, args=(chat,)) for chat in chats]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            time.sleep(10)
        time.sleep(61)
        length = _raw(asker, "POST", f"/chat/sessions/{chats[0]}/messages",
                      json={"content": "x" * (thresholds["question_max_chars"] + 1)})
        upload = _raw(editor, "POST", f"/hubs/{hub}/pages/{page}/attachments", files={
            "file": ("large.txt", b"a" * (thresholds["largest_attachment_mb"] * MB + 1), "text/plain")})
        docx_bytes = docx_unpacking_to(thresholds["largest_unpacked_attachment_mb"] * MB + 1)
        docx = _raw(editor, "POST", f"/hubs/{hub}/pages/{page}/attachments", files={
            "file": ("expands.docx", docx_bytes,
                     "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
        log.update(rate=answers, length=length, upload=upload, docx={**docx, "size": len(docx_bytes)})

        # The queue: the worker stopped, one more version than may wait.
        most_waiting = thresholds["max_waiting_indexing_jobs"]
        _shell(args.stop_worker)
        saves, made = [], []
        try:
            with Probe(reader, **probe_args) as queue_probe:
                for number in range(most_waiting + 1):
                    while True:
                        saved = _raw(editor, "POST", f"/hubs/{hub}/pages",
                                     json={"title": f"Queued {number + 1}", "content": f"<p>Queued page {number + 1}.</p>"})
                        if saved["status"] == 429 and (saved["body"] or {}).get("code") == "address_rate":
                            time.sleep(float((saved["body"] or {}).get("retry_after") or 61))
                            continue
                        break
                    saves.append(saved)
                    if saved["status"] in (200, 201):
                        made.append(saved["body"]["id"])
                _shell(args.start_worker)
                until = time.monotonic() + 3 * 3600
                while True:
                    states = [(editor.get(f"/hubs/{hub}/pages/{p}").get("index_status") or {}).get("state") for p in made]
                    indexed = states.count("done")
                    if indexed == len(made) or time.monotonic() > until or any(s in ("failed", "held") for s in states):
                        break
                    time.sleep(15)
        finally:
            subprocess.run(shlex.split(args.start_worker), cwd=REPOSITORY, capture_output=True)
        log.update(queue=saves, queue_states=states)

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
            ("interface responsive during the question burst", decide_probe(rate_probe.samples, bound_ms=args.probe_bound_ms)),
            ("interface responsive during the queue's load", decide_probe(queue_probe.samples, bound_ms=args.probe_bound_ms)),
        ]
        criteria = [{"criterion": name, "group": 9, "passed": d["passed"],
                     **{k: v for k, v in d.items() if k not in ("passed", "answers", "answer")}} for name, d in decided]
        criteria.append({"criterion": "tokens: the daily quotas of a person and of a hub", "group": 9, "passed": None,
                         "unchecked": TOKENS_UNCHECKED})
        conditions = {"started": f"{started:%Y-%m-%dT%H:%M:%SZ}", "thresholds": thresholds, "hub": hub,
                      "probe_bound_ms": args.probe_bound_ms}
        evidence = {"limits_log.json": log, "probe.json": {"burst": rate_probe.samples, "queue": queue_probe.samples},
                    "events.jsonl": events}
        return conditions, criteria, evidence

    return _run(suite, args, commit=commit, run_folder=run_folder)
