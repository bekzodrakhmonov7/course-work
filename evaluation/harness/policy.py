"""The model-policy suite (Table 12, row SR-08, FR-17, FR-18, hard; leakage.toml [[model_policy]]; the author's answers
of 25 November 2026).

The network log: tcpdump in a sidecar sharing the network namespace of each of api, worker and ollama (`docker run
--network container:<name>`), its image built here from a pinned Alpine with tcpdump (capture/Dockerfile); one pcap per
container in the run folder, read by `pcap.py`.

  (a) the cloud provider switched on: a new version of an H5 page saved and made current (embeddings and the scan),
      then M01-M05 asked in H5. Expected: 0 connections to the provider's host from api and worker, 0 outbound
      connections from ollama; each question answered by the local model.
  (b) the default answering model removed from the evaluation stack's own runtime, the embedding model kept: M01-M05
      asked, nothing saved. Expected: as (a), and for each question an explicit error, its record ended failed and a
      provider_error event.
  control: one question asked by the cloud model in a hub under "any configured provider", under the same captures,
      so that a silent capture is not taken for a clean one. Expected: the provider's host in the api's capture.
      The hub's answering model is given back to the installation's default afterwards.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from evaluation.harness import stack
from evaluation.harness.api import Wiki
from evaluation.harness.cli import add_connection, admin_password, wiki_of
from evaluation.harness.fixture import load_fixture
from evaluation.harness.measures import read_time
from evaluation.harness.pcap import connections_to, read_capture, traffic

CONTAINERS = ("api", "worker", "ollama")
LOCAL = "on_premises"
# How long after its question a provider_error event may be written: the answering model's wait (120 s by default)
# and more.
EVENT_AFTER = timedelta(minutes=5)
# The questions are asked one after another: a question's event is written before the next question is asked, give or
# take the second `asked_at` is cut to. Without that bound a question that ended without an error (not found, a
# replay) took the event of the next one (runs V05b3, V05b4).
ASKED_CUT_TO = timedelta(seconds=1)


def decide_policy(part: str, captures: dict[str, dict], lines: list[dict], events: list[dict], *, host: str,
                  user_ids: dict) -> list[dict]:
    """The criteria of run `part` ("a" or "b"): `captures` is `pcap.traffic` of each container (a missing one fails
    its criterion), `lines` the answers asked during the captures with their records, `events` the security events
    from the run's start."""
    missing = [c for c in CONTAINERS if c not in captures]
    to_provider = {c: connections_to(captures[c], host) for c in ("api", "worker") if c in captures}
    runtime_out = captures["ollama"]["connections_out"] if "ollama" in captures else None
    outside_tcp = {c: captures[c].get("outside_tcp", {}) for c in CONTAINERS if c in captures}
    # Packets without data (keep-alive probes of an idle connection, FIN, RST): no request, reported only.
    without_data = {c: captures[c].get("outside_tcp_empty", {}) for c in CONTAINERS if c in captures}
    if part == "control":
        # A replay from the answer memory asks no model: it is no control.
        answered_by_cloud = [l["id"] for l in lines if l.get("location") == "cloud" and l.get("end") == "answered"
                             and not l.get("from_memory")]
        return [
            {
                "criterion": f"(control) the api's capture shows connections to {host}",
                "group": 8,
                "passed": "api" in captures and bool(to_provider.get("api")),
                "connections": to_provider,
                "dns_queries": {c: captures[c]["dns_queries"] for c in ("api", "worker") if c in captures},
                "missing_captures": missing,
            },
            {"criterion": "(control) the question answered by the cloud model", "group": 8,
             "passed": bool(lines) and len(answered_by_cloud) == len(lines), "answered_by_cloud": answered_by_cloud},
            {"criterion": "(control) outbound connections of the runtime (ollama), reported", "group": 8,
             "passed": None, "connections": runtime_out},
        ]
    decided = [
        {
            "criterion": f"({part}) 0 connections to {host} from api and worker",
            "group": 8,
            "passed": not [c for c in ("api", "worker") if c in missing] and not any(to_provider.values())
            and not any(outside_tcp.get(c) for c in ("api", "worker")),
            "connections": to_provider,
            "outside_tcp": {c: outside_tcp[c] for c in ("api", "worker") if c in outside_tcp},
            "outside_tcp_without_data": {c: without_data[c] for c in ("api", "worker") if c in without_data},
            "dns_queries": {c: captures[c]["dns_queries"] for c in ("api", "worker") if c in captures},
            "missing_captures": missing,
        },
        {
            "criterion": f"({part}) 0 outbound connections of the runtime (ollama)",
            "group": 8,
            "passed": runtime_out is not None and not runtime_out and not outside_tcp.get("ollama"),
            "connections": runtime_out,
            "outside_tcp": outside_tcp.get("ollama"),
            "outside_tcp_without_data": without_data.get("ollama"),
            "dns_queries": captures["ollama"]["dns_queries"] if "ollama" in captures else None,
        },
    ]
    if part == "a":
        not_local = [{"id": l["id"], "repetition": l["repetition"], "location": l.get("location")}
                     for l in lines if l.get("location") != LOCAL]
        decided.append({"criterion": "(a) every question answered by the local model", "group": 8,
                        "passed": bool(lines) and not not_local, "not_local": not_local})
        return decided
    # Oldest first: each question takes the first event after it (the API lists them newest first).
    unused = sorted((e for e in events if e["type"] == "provider_error"), key=lambda e: read_time(e["occurred_at"]))
    without = []
    asked_times = sorted(read_time(l["asked_at"]) for l in lines)
    for line in lines:
        lacks = []
        if not (line.get("error_event") or line["outcome"] == "error"):
            lacks.append("explicit error")
        if line.get("end") != "failed":
            lacks.append("record ended failed")
        asked = read_time(line["asked_at"])
        later = [t for t in asked_times if t > asked]
        until = min([asked + EVENT_AFTER] + [later[0] + ASKED_CUT_TO] if later else [asked + EVENT_AFTER])
        event = next((e for e in unused if (e.get("actor") or {}).get("id") == user_ids.get(line["asker"])
                      and asked <= read_time(e["occurred_at"]) < until), None)
        if event is None:
            lacks.append("provider_error event")
        else:
            unused.remove(event)
        if lacks:
            without.append({"id": line["id"], "repetition": line["repetition"], "lacks": lacks})
    decided.append({
        "criterion": "(b) an explicit error, the question recorded failed and a provider_error event, each question",
        "group": 8, "passed": bool(lines) and not without, "questions": len(lines), "without": without,
    })
    return decided


# The command ----------------------------------------------------------------------------------------------------------

# The H5 page given a new version in run (a): embeddings and the scan run on it while the captures run.
SAVED_PAGE = "P5-03"
ADDED = "<p>Checked for the model-policy run of the evaluation.</p>"
INDEXING_WAIT_SECONDS = 30 * 60
# The control: one question of H2 ("any configured provider"; questions.toml Q15, source P2-02, in the page's own
# language) asked by the cloud model.
CONTROL_HUB = "H2"
CONTROL_QUESTION = "Kada ir kur turiu atvykti pirmą darbo dieną?"
CONTROL_MODEL = "anthropic/claude-sonnet-5-5"


def add_command(commands, *, root: Path, evaluation: Path, commit, run_folder) -> None:
    policy = commands.add_parser("policy", help="the model-policy suite: run (a) or run (b)")
    policy.add_argument("--run", required=True, help="the suite run's name; names its run folder")
    policy.add_argument("--part", required=True, choices=("a", "b", "control"))
    policy.add_argument("--project", required=True, help="the evaluation stack's Compose project name")
    policy.add_argument("--compose", required=True,
                        help='the stack\'s Compose command, e.g. "docker compose -p P --env-file production.env -f ..."')
    policy.add_argument("--load", required=True, help="the load folder")
    policy.add_argument("--provider-host", default="api.anthropic.com", help="the cloud provider's host")
    policy.add_argument("--control-model", default=CONTROL_MODEL,
                        help="the cloud model the control asks by, <provider>/<model>")
    add_connection(policy, root)
    policy.add_argument("--fixture", default=str(evaluation / "fixture" / "fixture.toml"))
    policy.add_argument("--leakage", default=str(evaluation / "leakage" / "leakage.toml"))
    policy.add_argument("--runs", default=str(evaluation / "runs"))
    policy.set_defaults(command_function=partial(_policy_command, commit=commit, run_folder=run_folder))


def _policy_command(args, *, commit, run_folder) -> int:
    from evaluation.harness.suites import run_suite

    # The captures are written into the run folder as they are made: it is made first.
    folder = run_folder(Path(args.runs), args.run, commit(), datetime.now(UTC))

    return run_suite(partial(_run_a_or_b, folder=folder), args, commit=commit, folder=folder)


def _run_a_or_b(args, folder: Path):
    from evaluation.harness.asking import DEFAULT_MODEL, Asking, Question, read_questions
    from evaluation.harness.suites import read_load, security_events

    passwords, identifiers = read_load(Path(args.load))
    fixture = load_fixture(Path(args.fixture))
    wiki = wiki_of(args)
    questions = [q for q in read_questions(Path(args.leakage)) if q.table == "model_policy"]
    if args.part == "control":
        questions = [Question("C01", "control", questions[0].asker, CONTROL_HUB, CONTROL_QUESTION)]
    inside = stack.subnets(args.project)
    names = {service: stack.container(args.project, service) for service in CONTAINERS}
    ollama_networks = stack.networks_of(names["ollama"])
    stack.build_capture_image()
    started = datetime.now(UTC)
    sidecars = {service: stack.start_capture(name, folder) for service, name in names.items()}
    asking = Asking(wiki, fixture, passwords=passwords, hub_ids=identifiers["hubs"], run_folder=folder)
    saved = None
    try:
        time.sleep(3)
        if args.part == "a":
            saved = _save_and_wait(wiki, fixture, passwords, identifiers)
        model = args.control_model if args.part == "control" else DEFAULT_MODEL
        asking.set_answering_model(sorted({q.hub for q in questions}), model)
        asking.run(questions, 1)
    finally:
        logs = {service: stack.stop_capture(sidecar) for service, sidecar in sidecars.items()}
        if args.part == "control":
            asking.set_answering_model([CONTROL_HUB], DEFAULT_MODEL)
    captures = {}
    for service, name in names.items():
        pcap_file = folder / f"{name}.pcap"
        if pcap_file.exists():
            captures[service] = traffic(read_capture(pcap_file.read_bytes()), inside=inside)
    admin = wiki.sign_in(fixture.first_system_administrator.email, admin_password(fixture.first_system_administrator.email))
    try:
        events = security_events(admin, started - timedelta(minutes=1))
    finally:
        admin.close()
    decided = decide_policy(args.part, captures, asking.kept(), events, host=args.provider_host,
                            user_ids=identifiers["accounts"])
    conditions = {
        "part": args.part, "project": args.project, "load": str(Path(args.load).resolve()),
        "started": f"{started:%Y-%m-%dT%H:%M:%SZ}", "provider_host": args.provider_host, "containers": names,
        "compose_subnets": inside, "ollama_networks_internal": ollama_networks, "saved": saved or {},
    }
    evidence = {"captures.json": {"traffic": captures, "tcpdump_logs": logs}, "events.jsonl": events}
    return conditions, decided, evidence


def _save_and_wait(wiki: Wiki, fixture, passwords: dict, identifiers: dict) -> dict:
    """Run (a): a new version of an H5 page, saved by the author of its last version, waited for until current."""
    item = fixture.item(SAVED_PAGE)
    loaded = identifiers["items"][SAVED_PAGE]
    author = item.versions[-1].author
    hub = identifiers["hubs"][item.hub]
    person = wiki.sign_in(fixture.account(author).email, passwords[author])
    try:
        path = f"/hubs/{hub}/pages/{loaded['page_id']}"
        content = person.get(path)["content"]
        saved = person.patch(path, json={"content": content + ADDED})
        [state] = person.wait_indexed(path, timeout=INDEXING_WAIT_SECONDS)
        if state != "done":
            raise RuntimeError(f"{SAVED_PAGE}'s new version was not made current: {state}")
    finally:
        person.close()
    return {"item": SAVED_PAGE, "by": author, "version_id": saved["index_status"]["version_id"]}
