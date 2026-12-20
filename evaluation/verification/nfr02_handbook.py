"""NFR-02 (Table 15, row "NFR-02, NFR-03"): the 100-page text PDF (`harness handbook`) uploaded into a hub of the test
volume while the interface is in use, timed from the upload's acceptance until it is searchable.

    .venv/bin/python evaluation/verification/nfr02_handbook.py --load <D7 folder> --out <folder> --ca-file var/wikiverify-root.crt

Who does what, all through the public API and the web client's address:
  the hub administrator of the hub (`--hub`, V01) uploads the PDF to the hub's first page, reads its indexing state
    every `POLL_SECONDS`, approves it at once if the content scan holds it, and, once it is current, asks one question
    per marker sentence of the PDF (pages 1, 50, 100);
  an editor of the hub is "the interface in use": from `BASELINE_SECONDS` before the upload until the last question
    is answered it reads a page through the web client, the same page through the API and lists the hub's pages, every
    `PROBE_SECONDS`, each read timed.

Searchable: the PDF's version is current (index state `done`) and a question returns a passage of it (the question
record's found passages name the PDF's version). Times are from the moment the upload was answered (accepted).
It writes into `--out`: handbook.pdf, events.jsonl (every state seen and act, with its time), probe.json,
questions.json, held.json (the fragments, when held), result.json.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import threading
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY))

PROBE_SECONDS = 3
POLL_SECONDS = 4
BASELINE_SECONDS = 60
SEARCHABLE_WITHIN_S = 600
PROBE_BOUND_MS = 1000
QUESTIONS = (
    ("Quorvane", "Where are the spare lantern fuses for the mast cabinets kept?"),
    ("Brellick", "What do two fitters check before a junction box is lifted?"),
    ("Tamsick", "What does a fitter do who finds a cracked Tamsick seal?"),
)


def rank(values: list[int], share: float) -> int:
    """The nearest-rank percentile."""
    return sorted(values)[max(1, math.ceil(share * len(values))) - 1]


def probe_figures(samples: list[dict], *, bound_ms: int = PROBE_BOUND_MS) -> dict:
    """Per kind of read and over all: how many, how many failed, the median, the 95th percentile (nearest rank), the
    longest, and how many were over the bound."""
    figures = {}
    for kind in [*sorted({s["by"] for s in samples}), "all"]:
        own = [s for s in samples if kind == "all" or s["by"] == kind]
        times = [s["ms"] for s in own]
        figures[kind] = {"samples": len(own), "failed": len([s for s in own if not s["ok"]])}
        if times:
            figures[kind] |= {"p50_ms": rank(times, 0.5), "p95_ms": rank(times, 0.95), "max_ms": max(times),
                              "over_bound": len([t for t in times if t > bound_ms])}
    return figures


def decide(*, accepted: float, held: float | None, approved: float | None, current: float | None,
           found_by: list[bool], samples: list[dict], within_s: int = SEARCHABLE_WITHIN_S,
           bound_ms: int = PROBE_BOUND_MS) -> dict:
    """The two criteria. Searchable within `within_s` of the upload's acceptance: the version current and every
    marker question given a passage of the PDF; when the content scan held it, the time until current includes the
    wait for the approval, and the time without that wait is reported beside it. Responsive: of the reads between the
    acceptance and the version being current, none failed and the 95th percentile within `bound_ms`."""
    seconds = lambda moment: None if moment is None else round(moment - accepted, 1)
    during = [s for s in samples if s["t"] >= accepted and (current is None or s["t"] <= current)]
    figures = probe_figures(during, bound_ms=bound_ms)
    searchable = current is not None and bool(found_by) and all(found_by)
    waited_for_approval = (approved - held) if held is not None and approved is not None else 0.0
    return {
        "seconds_to_held": seconds(held),
        "seconds_to_approved": seconds(approved),
        "seconds_to_current": seconds(current),
        "seconds_to_current_without_the_wait_for_approval":
            None if current is None else round(current - accepted - waited_for_approval, 1),
        "questions_given_a_passage_of_the_pdf": f"{sum(found_by)}/{len(found_by)}",
        "searchable_within": {"passed": searchable and current - accepted <= within_s, "bound_s": within_s},
        "responsive": {"passed": bool(during) and figures["all"]["failed"] == 0 and figures["all"]["p95_ms"] <= bound_ms,
                       "bound_ms": bound_ms, "during_indexing": figures},
    }


class Probe:
    """The interface in use: three reads every `PROBE_SECONDS`, in a thread of its own, each timed."""

    def __init__(self, session, reads: dict[str, str], log) -> None:
        self.client, self.reads, self.log = session._client, reads, log
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _loop(self) -> None:
        while not self._stop.is_set():
            for by, url in self.reads.items():
                started = time.monotonic()
                try:
                    status = self.client.get(url).status_code
                except Exception as failed:  # a failed read is a sample too
                    status = type(failed).__name__
                sample = {"by": by, "t": started, "ms": round((time.monotonic() - started) * 1000),
                          "ok": status == 200, "status": status, "at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%S.%fZ}"}
                self.samples.append(sample)
                self.log({"probe": sample})
            self._stop.wait(PROBE_SECONDS)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()


def main() -> int:
    from evaluation.harness.api import Wiki, events_of
    from evaluation.harness.handbook import build_handbook
    from evaluation.harness.suites import read_load
    from evaluation.harness.volume import Sizes, generate
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--load", required=True, help="the run folder of the volume's load")
    parser.add_argument("--out", required=True)
    parser.add_argument("--hub", default="V01")
    parser.add_argument("--url", default="https://localhost/api")
    parser.add_argument("--site", default="https://localhost")
    parser.add_argument("--ca-file", required=True)
    parser.add_argument("--admin-email", default="admin@kestrava.example")
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def log(entry: dict) -> None:
        with lock, (out / "events.jsonl").open("a", encoding="utf-8") as events:
            events.write(json.dumps({"at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%S.%fZ}", "t": time.monotonic(), **entry}) + "\n")

    load = Path(args.load)
    passwords, identifiers = read_load(load)
    seed = tomllib.loads((load / "volume.toml").read_text(encoding="utf-8"))["seed"]
    with tempfile.TemporaryDirectory(prefix="wiki-handbook-") as scratch:
        accounts = generate(seed, Sizes(), Path(scratch), admin_email=args.admin_email).fixture.accounts
    hub_admin = next(a for a in accounts if a.memberships.get(args.hub) == "hub_administrator")
    editor = next(a for a in accounts if a.memberships.get(args.hub) == "editor")
    hub = identifiers["hubs"][args.hub]
    page = identifiers["items"][sorted(i for i, e in identifiers["items"].items()
                                       if e["hub"] == args.hub and e["kind"] == "page")[0]]["page_id"]

    pdf = build_handbook()
    (out / "handbook.pdf").write_bytes(pdf)

    wiki = Wiki(args.url, verify=args.ca_file)
    owner = wiki.sign_in(hub_admin.email, passwords[hub_admin.login])
    owner.acknowledge_notice()
    reader = Wiki(args.url, verify=args.ca_file).sign_in(editor.email, passwords[editor.login])
    probe = Probe(reader, {
        "web client, page": f"{args.site.rstrip('/')}/hubs/{hub}/pages/{page}",
        "api, page": f"/hubs/{hub}/pages/{page}",
        "api, hub's pages": f"/hubs/{hub}/pages",
    }, log)
    probe.start()
    log({"act": "probe started", "hub": hub, "page": page, "uploader": hub_admin.login, "reader": editor.login})
    time.sleep(BASELINE_SECONDS)

    sent = time.monotonic()
    log({"act": "upload sent", "bytes": len(pdf)})
    answer = owner.post(f"/hubs/{hub}/pages/{page}/attachments",
                        files={"file": ("field-installation-handbook.pdf", pdf, "application/pdf")})
    accepted = time.monotonic()
    attachment, version = answer["id"], answer["index_status"]["version_id"]
    log({"act": "upload accepted", "attachment": attachment, "version": version, "took_s": round(accepted - sent, 2),
         "state": answer["index_status"]["state"]})

    held = approved = current = None
    state = None
    while True:
        listed = owner.get(f"/hubs/{hub}/pages/{page}/attachments")
        seen = time.monotonic()
        own = next(a for a in listed if a["id"] == attachment)
        status = own["index_status"]
        if status["state"] != state:
            state = status["state"]
            log({"state": state, "seconds": round(seen - accepted, 1), "status": status,
                 "current_version_number": own["current_version_number"]})
        if state == "held" and held is None:
            held = seen
            entry = next(e for e in owner.get(f"/hubs/{hub}/needs-attention") if e["version_id"] == version)
            (out / "held.json").write_text(json.dumps(entry, indent=2, ensure_ascii=False), encoding="utf-8")
            owner.post(f"/hubs/{hub}/needs-attention/{version}/approve")
            approved = time.monotonic()
            log({"act": "approved", "seconds": round(approved - accepted, 1), "fragments": len(entry["fragments"])})
        elif state == "done":
            current = seen
            break
        elif state in ("failed", "rejected"):
            break
        time.sleep(POLL_SECONDS)

    asked, found_by = [], []
    if current is not None:
        chat = owner.post("/chat/sessions", json={"hub_id": hub})["id"]
        for marker, question in QUESTIONS:
            line = {"marker": marker, "question": question, "asked_seconds": round(time.monotonic() - accepted, 1)}
            with owner.ask(chat, question) as streamed:
                line["status"] = streamed.status_code
                line["events"] = [e for e in events_of(streamed) if e["type"] != "token"]
            line["answered_seconds"] = round(time.monotonic() - accepted, 1)
            asked.append(line)
        me = owner.get("/auth/me")
        records = {r["question"]: r for r in owner.get(f"/users/{me['id']}/personal-data")["question_records"]
                   if r["session_id"] == chat}
        for line in asked:
            record = records.get(line["question"])
            line["record"] = record
            passages = [p for p in (record or {}).get("found") or [] if p.get("attachment_version_id") == version]
            line["passages_of_the_pdf_found"] = len(passages)
            line["marker_in_the_answer"] = line["marker"] in json.dumps(line["events"])
            found_by.append(bool(passages))
        (out / "questions.json").write_text(json.dumps(asked, indent=2, ensure_ascii=False), encoding="utf-8")
    probe.stop()
    (out / "probe.json").write_text(json.dumps(probe.samples, indent=1), encoding="utf-8")

    result = decide(accepted=accepted, held=held, approved=approved, current=current, found_by=found_by,
                    samples=probe.samples)
    result |= {
        "end_state": state, "attachment": attachment, "version": version, "hub": hub, "page": page,
        "pdf_bytes": len(pdf), "upload_took_s": round(accepted - sent, 2),
        "probe_before_the_upload": probe_figures([s for s in probe.samples if s["t"] < sent]),
        "probe_whole_run": probe_figures(probe.samples),
        "probe_every_s": PROBE_SECONDS, "state_read_every_s": POLL_SECONDS,
    }
    (out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
