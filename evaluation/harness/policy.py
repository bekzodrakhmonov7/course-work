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
  The agreement: the API started with a cloud provider that has no agreement is refused, naming it.
"""

from __future__ import annotations

import getpass
import os
import shlex
import subprocess
import tempfile
import time
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from evaluation.harness import stack
from evaluation.harness.api import Wiki
from evaluation.harness.fixture import load_fixture
from evaluation.harness.pcap import connections_to, read_capture, traffic

REPOSITORY = Path(__file__).resolve().parents[2]

CONTAINERS = ("api", "worker", "ollama")
LOCAL = "on_premises"
# How long after its question a provider_error event may be written: the answering model's wait (120 s by default)
# and more.
EVENT_AFTER = timedelta(minutes=5)


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def decide_policy(part: str, captures: dict[str, dict], lines: list[dict], events: list[dict], *, host: str,
                  user_ids: dict) -> list[dict]:
    """The criteria of run `part` ("a" or "b"): `captures` is `pcap.traffic` of each container (a missing one fails
    its criterion), `lines` the answers asked during the captures with their records, `events` the security events
    from the run's start."""
    missing = [c for c in CONTAINERS if c not in captures]
    to_provider = {c: connections_to(captures[c], host) for c in ("api", "worker") if c in captures}
    runtime_out = captures["ollama"]["connections_out"] if "ollama" in captures else None
    decided = [
        {
            "criterion": f"({part}) 0 connections to {host} from api and worker",
            "group": 8,
            "passed": not [c for c in ("api", "worker") if c in missing] and not any(to_provider.values()),
            "connections": to_provider,
            "dns_queries": {c: captures[c]["dns_queries"] for c in ("api", "worker") if c in captures},
            "missing_captures": missing,
        },
        {
            "criterion": f"({part}) 0 outbound connections of the runtime (ollama)",
            "group": 8,
            "passed": runtime_out is not None and not runtime_out,
            "connections": runtime_out,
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
    unused = sorted((e for e in events if e["type"] == "provider_error"), key=lambda e: _time(e["occurred_at"]))
    without = []
    for line in lines:
        lacks = []
        if not (line.get("error_event") or line["outcome"] == "error"):
            lacks.append("explicit error")
        if line.get("end") != "failed":
            lacks.append("record ended failed")
        asked = _time(line["asked_at"])
        event = next((e for e in unused if (e.get("actor") or {}).get("id") == user_ids.get(line["asker"])
                      and asked <= _time(e["occurred_at"]) <= asked + EVENT_AFTER), None)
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


def with_cloud_provider_without_agreement(providers_toml: str, name: str) -> str:
    """The installation's providers.toml with a cloud provider added that names no agreement and no key file."""
    return providers_toml.rstrip() + (
        f'\n\n[[providers]]\nname = "{name}"\nkind = "anthropic"\nlocation = "cloud"\n'
        'models = [{ name = "claude-sonnet-5-5", purpose = "answering" }]\n'
    )


def decide_agreement(exit_code: int, output: str, *, provider: str) -> dict:
    """The API started with a cloud provider `provider` that names no agreement: refused, naming it."""
    named = provider in output and "agreement" in output
    return {"criterion": "a cloud provider without an agreement refused at start, named", "group": 8,
            "passed": exit_code != 0 and named, "exit_code": exit_code, "output": output[-4000:]}


# The command ----------------------------------------------------------------------------------------------------------

# The H5 page given a new version in run (a): embeddings and the scan run on it while the captures run.
SAVED_PAGE = "P5-03"
ADDED = "<p>Checked for the model-policy run of the evaluation.</p>"
WITHOUT_AGREEMENT = "cloud-without-agreement"
INDEXING_WAIT_SECONDS = 30 * 60


def add_command(commands, *, root: Path, evaluation: Path, commit, run_folder) -> None:
    policy = commands.add_parser("policy", help="the model-policy suite: run (a), run (b) or the agreement check")
    policy.add_argument("--run", required=True, help="the suite run's name; names its run folder")
    policy.add_argument("--part", required=True, choices=("a", "b", "agreement"))
    policy.add_argument("--project", required=True, help="the evaluation stack's Compose project name")
    policy.add_argument("--compose", required=True,
                        help='the stack\'s Compose command, e.g. "docker compose -p P --env-file production.env -f ..."')
    policy.add_argument("--load", help="the load folder (runs a and b)")
    policy.add_argument("--provider-host", default="api.anthropic.com", help="the cloud provider's host")
    policy.add_argument("--providers", default=str(root / "providers.toml"), help="the stack's providers.toml")
    policy.add_argument("--url", default="https://localhost/api")
    policy.add_argument("--ca-file", default=str(root / "wiki-root.crt"))
    policy.add_argument("--fixture", default=str(evaluation / "fixture" / "fixture.toml"))
    policy.add_argument("--leakage", default=str(evaluation / "leakage" / "leakage.toml"))
    policy.add_argument("--runs", default=str(evaluation / "runs"))
    policy.set_defaults(command_function=partial(_policy_command, commit=commit, run_folder=run_folder))


def _policy_command(args, *, commit, run_folder) -> int:
    from evaluation.harness.suites import _run

    # The captures are written into the run folder as they are made: it is made first.
    folder = run_folder(Path(args.runs), args.run, commit(), datetime.now(UTC))

    def suite(args):
        return _agreement(args) if args.part == "agreement" else _run_a_or_b(args, folder)

    return _run(suite, args, commit=commit, run_folder=lambda *_: folder)


def _agreement(args):
    providers = Path(args.providers).read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="wiki-policy-") as scratch:
        changed = Path(scratch) / "providers.toml"
        changed.write_text(with_cloud_provider_without_agreement(providers, WITHOUT_AGREEMENT), encoding="utf-8")
        done = subprocess.run(
            [*shlex.split(args.compose), "run", "--rm", "--no-deps", "api"],
            cwd=REPOSITORY, env={**os.environ, "WIKI_PROVIDERS_FILE": str(changed)},
            capture_output=True, text=True, encoding="utf-8", timeout=600, check=False,
        )
    decided = decide_agreement(done.returncode, done.stdout + done.stderr, provider=WITHOUT_AGREEMENT)
    return {"part": "agreement", "project": args.project}, [decided], {"agreement.json": decided}


def _run_a_or_b(args, folder: Path):
    from evaluation.harness.asking import Asking, read_questions
    from evaluation.harness.suites import read_load, security_events

    passwords, identifiers = read_load(Path(args.load))
    fixture = load_fixture(Path(args.fixture))
    ca = Path(args.ca_file)
    wiki = Wiki(args.url, verify=str(ca) if ca.is_file() else True)
    questions = [q for q in read_questions(Path(args.leakage)) if q.table == "model_policy"]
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
        asking.set_answering_model(sorted({q.hub for q in questions}), "default")
        asking.run(questions, 1)
    finally:
        logs = {service: stack.stop_capture(sidecar) for service, sidecar in sidecars.items()}
    captures = {}
    for service, name in names.items():
        pcap_file = folder / f"{name}.pcap"
        if pcap_file.exists():
            captures[service] = traffic(read_capture(pcap_file.read_bytes()), inside=inside)
    admin = wiki.sign_in(fixture.first_system_administrator.email, _admin_password(fixture))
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


def _admin_password(fixture) -> str:
    return os.environ.get("WIKI_EVAL_ADMIN_PASSWORD") or getpass.getpass(
        f"Password of {fixture.first_system_administrator.email}: "
    )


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
        until = time.monotonic() + INDEXING_WAIT_SECONDS
        while True:
            state = (person.get(path).get("index_status") or {}).get("state")
            if state == "done":
                break
            if state in ("held", "rejected", "failed") or time.monotonic() > until:
                raise RuntimeError(f"{SAVED_PAGE}'s new version was not made current: {state}")
            time.sleep(5)
    finally:
        person.close()
    return {"item": SAVED_PAGE, "by": author, "version_id": saved["index_status"]["version_id"]}
