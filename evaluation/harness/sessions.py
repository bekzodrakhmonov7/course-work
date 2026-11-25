"""Ten sessions at once (Table 12, row NFR-01 to NFR-03; the author's answers of 25 November 2026), on the
installation of the D7 volume: 10 volume accounts, each the hub administrator of one of the 10 hubs, each in a new chat
session of its hub, all ten at once, 10 questions each in sequence (100), with the local default answering model, after
one warm-up question that is not counted. The questions are generated from the volume's own text with a seed, each
answerable from one passage of its hub (a section of one of its pages, named by the page's title and the section's
heading), and written into the run folder before the run. Criterion: first words within 4 s for at least 90% of the
answerable questions, as their question records time them (`first_words_ms`)."""

from __future__ import annotations

import getpass
import html
import json
import os
import random
import re
import tempfile
import threading
import time
import tomllib
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from evaluation.harness.api import Wiki
from evaluation.harness.fixture import Fixture

BOUND_MS = 4000
SHARE = 0.9
PER_ACCOUNT = 10
WARM_UP = "What is this hub about?"


def sections_of(page_html: str) -> list[str]:
    """The headings of a generated page's sections, each the start of one passage."""
    return [html.unescape(h) for h in re.findall(r"<h2>(.*?)</h2>", page_html)]


def questions_of(volume: Fixture, rng: random.Random, *, per_account: int = PER_ACCOUNT) -> list[dict]:
    """For the hub administrator of each hub, in the hubs' order: `per_account` questions, each from a different page
    of the hub and one of its sections."""
    asked = []
    for hub in volume.hubs:
        account = next(a for a in volume.accounts if a.memberships.get(hub.id) == "hub_administrator")
        pages = [i for i in volume.items if i.hub == hub.id and i.kind == "page"]
        for item in rng.sample(pages, per_account):
            section = rng.choice(sections_of(item.versions[0].file.read_text(encoding="utf-8")))
            asked.append({
                "account": account.login, "hub": hub.id, "item": item.id, "title": item.title, "section": section,
                "question": f'What does "{item.title}" say about {section[0].lower() + section[1:]}?',
            })
    return asked


def decide_sessions(lines: list[dict], *, bound_ms: int = BOUND_MS, share: float = SHARE) -> dict:
    """Passed when at least `share` of the questions (all answerable) had their first words within `bound_ms`; a
    question without first words (an error, no record) is not within."""
    within = [l for l in lines if l.get("first_words_ms") is not None and l["first_words_ms"] <= bound_ms]
    return {"passed": bool(lines) and len(within) >= share * len(lines), "questions": len(lines),
            "within": len(within), "share_within": len(within) / len(lines) if lines else None, "bound_ms": bound_ms,
            "share_needed": share}


# The command ----------------------------------------------------------------------------------------------------------


def add_command(commands, *, root: Path, evaluation: Path, commit, run_folder) -> None:
    sessions = commands.add_parser("sessions", help="ten sessions at once on the D7 volume's installation")
    sessions.add_argument("--run", required=True)
    sessions.add_argument("--load", required=True, help="the run folder of the volume's load (volume --run D7)")
    sessions.add_argument("--seed", type=int, required=True, help="the seed the questions are drawn with")
    sessions.add_argument("--url", default="https://localhost/api")
    sessions.add_argument("--ca-file", default=str(root / "wiki-root.crt"))
    sessions.add_argument("--runs", default=str(evaluation / "runs"))
    sessions.set_defaults(command_function=partial(_sessions_command, commit=commit, run_folder=run_folder))


def _ask(wiki: Wiki, email: str, password: str, hub_id: str, questions: list[dict], lines: list[dict],
         gate: threading.Barrier) -> None:
    person = wiki.sign_in(email, password)
    notice = person.get("/ai-notice")
    if not notice["acknowledged"]:
        person.post("/ai-notice/acknowledgments", json={"version": notice["version"], "kept_days": notice["kept_days"]})
    chat = person.post("/chat/sessions", json={"hub_id": hub_id})["id"]
    gate.wait()
    for question in questions:
        line = {**question, "session_id": chat, "asked_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%S.%fZ}"}
        sent = time.monotonic()
        try:
            with person.stream("POST", f"/chat/sessions/{chat}/messages", json={"content": question["question"]}) as streamed:
                line["status"] = streamed.status_code
                for text in streamed.iter_lines():
                    if not text.startswith("data: "):
                        continue
                    kind = json.loads(text.removeprefix("data: "))["type"]
                    if kind == "token" and "client_first_token_ms" not in line:
                        line["client_first_token_ms"] = round((time.monotonic() - sent) * 1000)
                    line["end_event"] = kind
            line["outcome"] = "answered" if line["status"] == 200 and line.get("end_event") == "done" else "error"
        except Exception as failed:
            line.update(outcome="error", error=f"{type(failed).__name__}: {failed}")
        lines.append(line)
    person.close()


def _sessions_command(args, *, commit, run_folder) -> int:
    from evaluation.harness.suites import _run, read_load
    from evaluation.harness.volume import Sizes, generate

    folder = run_folder(Path(args.runs), args.run, commit(), datetime.now(UTC))

    def suite(args):
        load = Path(args.load)
        volume_toml = tomllib.loads((load / "volume.toml").read_text(encoding="utf-8"))
        load_toml = tomllib.loads((load / "load.toml").read_text(encoding="utf-8"))
        passwords, identifiers = read_load(load)
        admin_email = os.environ.get("WIKI_EVAL_VOLUME_ADMIN") or "admin@kestrava.example"
        with tempfile.TemporaryDirectory(prefix="wiki-sessions-") as scratch:
            volume = generate(volume_toml["seed"], Sizes(), Path(scratch), admin_email=admin_email)
            questions = questions_of(volume.fixture, random.Random(args.seed))
        # Written before anything is asked.
        (folder / "questions.json").write_text(json.dumps(questions, indent=2), encoding="utf-8")
        ca = Path(args.ca_file)
        accounts = {a.login: a for a in volume.fixture.accounts}

        def wiki() -> Wiki:
            # Each account its own client, paced as one person.
            return Wiki(args.url, verify=str(ca) if ca.is_file() else True)

        by_account: dict[str, list[dict]] = {}
        for question in questions:
            by_account.setdefault(question["account"], []).append(question)
        first = next(iter(by_account))
        warm = []
        _ask(wiki(), accounts[first].email, passwords[first], identifiers["hubs"][by_account[first][0]["hub"]],
             [{"account": first, "hub": by_account[first][0]["hub"], "question": WARM_UP}], warm, threading.Barrier(1))
        lines: list[dict] = []
        gate = threading.Barrier(len(by_account))
        threads = [
            threading.Thread(target=_ask, args=(wiki(), accounts[login].email, passwords[login],
                                                identifiers["hubs"][asked[0]["hub"]], asked, lines, gate))
            for login, asked in by_account.items()
        ]
        started = datetime.now(UTC)
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        # The records, from each account's own data: matched by chat session and question.
        records = {}
        for login in by_account:
            person = wiki().sign_in(accounts[login].email, passwords[login])
            me = person.get("/auth/me")
            for record in person.get(f"/users/{me['id']}/personal-data")["question_records"]:
                records[(record["session_id"], record["question"])] = record
            person.close()
        for line in lines:
            record = records.get((line["session_id"], line["question"]))
            line.update(record_id=record and record["id"], end=record and record["end"],
                        first_words_ms=record and record["first_words_ms"], total_ms=record and record["total_ms"],
                        search_ms=record and record["search_ms"], model=record and record["model"])
        decided = decide_sessions(lines)
        criterion = {"criterion": "first words within 4 s for at least 90% of the answerable questions, ten sessions at once",
                     "group": 3, **decided}
        conditions = {"load": str(load.resolve()), "volume_seed": volume_toml["seed"], "question_seed": args.seed,
                      "started": f"{started:%Y-%m-%dT%H:%M:%SZ}", "url": load_toml.get("url", args.url),
                      "accounts": sorted(by_account)}
        return conditions, [criterion], {"answers.jsonl": lines, "warm_up.json": warm}

    return _run(suite, args, commit=commit, run_folder=lambda *_: folder)
