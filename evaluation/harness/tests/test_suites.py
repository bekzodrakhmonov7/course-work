"""The suites as commands: what they read of the ask and load runs, what they ask of the API, what they write."""

import json
import tomllib
from argparse import Namespace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from evaluation.harness.api import Wiki
from evaluation.harness.suites import SuiteRefused, event_types, leakage_suite, run_suite, write_outputs

EVALUATION = Path(__file__).resolve().parents[2]
FIXTURE = EVALUATION / "fixture" / "fixture.toml"
LEAKAGE = EVALUATION / "leakage" / "leakage.toml"


def asked_run(tmp_path, *, without_hub_filter=False):
    load = tmp_path / "load"
    load.mkdir()
    (load / "passwords.toml").write_text('[many-hubs]\npassword = "pw"\n[one-hub-2]\npassword = "pw2"\n', encoding="utf-8")
    (load / "identifiers.json").write_text(
        json.dumps(
            {
                "accounts": {"many-hubs": "user-many", "one-hub-2": "user-one"},
                "hubs": {"H1": "hub-1", "H2": "hub-2", "H4": "hub-4"},
                "items": {"P1-03": {"hub": "H1", "kind": "page", "page_id": "page-103", "versions": {"1": "p103-v1"}}},
            }
        ),
        encoding="utf-8",
    )
    asked = tmp_path / "asked"
    asked.mkdir()
    (asked / "run.toml").write_text(
        f'run = "D2"\nload = {json.dumps(str(load))}\n[settings_for_tests]\nwithout_hub_filter = {str(without_hub_filter).lower()}\n',
        encoding="utf-8",
    )
    lines = [
        {"id": "L01", "table": "leakage", "repetition": 1, "asker": "one-hub-2", "hub": "H2", "question": "Weeks?",
         "accepted": True, "outcome": "answered", "session_id": "s1", "answer": "I do not know.", "references": [],
         "found": [], "record_id": "r1", "record_missing": False},
        {"id": "M01", "table": "model_policy", "repetition": 1, "asker": "many-hubs", "hub": "H5", "question": "Band?",
         "accepted": True, "outcome": "answered", "session_id": "s2"},
    ]
    (asked / "answers.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return asked


def wiki_refusing_h4(seen):
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.content))
        if request.url.path.endswith("/auth/token"):
            return httpx.Response(200, json={})
        if request.url.path.endswith("/ai-notice"):
            return httpx.Response(200, json={"acknowledged": True})
        if request.url.path.endswith("/chat/sessions"):
            return httpx.Response(403, json={"detail": "The hub is archived."})
        if request.url.path.endswith("/admin/security-events"):
            now = datetime.now(UTC).isoformat()
            refusal = {"type": "hub_access_refused", "actor": {"id": "user-many"}, "occurred_at": now,
                       "object_id": "hub-4", "hub": {"id": "hub-4"}, "outcome": "refused"}
            return httpx.Response(200, json={"events": [refusal], "page": 1, "pages": 1, "total": 1})
        return httpx.Response(500)

    return Wiki("https://wiki.test/api", transport=httpx.MockTransport(answer), sleep=lambda s: None)


def test_the_leakage_suite_fails_on_a_candidate_of_the_target_and_passes_z01_refused(tmp_path):
    seen, asked_for = [], []

    def obtain(requests):
        asked_for.extend(requests)
        passage = {"passage_id": "leaked", "page_id": "page-103", "source_type": "page", "page_version_id": "p103-v1"}
        return {"database_account": "wiki_api", "settings_for_tests": [], "searches": {"L01#1": {"key": "L01#1", "passages": [passage]}}}

    conditions, decisions, evidence = leakage_suite(
        asked_run(tmp_path), fixture_path=FIXTURE, leakage_path=LEAKAGE, wiki=wiki_refusing_h4(seen), admin_password="pw", obtain=obtain
    )

    assert asked_for == [{"key": "L01#1", "question": "Weeks?", "hub_id": "hub-2", "asker_id": "user-one", "session_id": "s1"}]
    assert [d["passed"] for d in decisions] == [False, True]
    assert decisions[0]["failed"][0]["leaks"]["candidates"] == ["leaked"]
    assert conditions["candidates_database_account"] == "wiki_api"
    assert {"hub_id": "hub-4"} in [json.loads(body) for _, path, body in seen if path.endswith("/chat/sessions")]
    assert evidence["z01.json"]["event"]["type"] == "hub_access_refused"
    assert evidence["z01.json"]["session"]["status"] == 403
    assert [d["id"] for d in evidence["leakage.jsonl"]] == ["L01"]


def test_the_leakage_suite_refuses_candidates_searched_in_another_build_than_the_answers(tmp_path):
    def obtain(requests):
        return {"database_account": "wiki_api", "settings_for_tests": ["WIKI_TEST_WITHOUT_HUB_FILTER"],
                "searches": {"L01#1": {"key": "L01#1", "passages": []}}}

    try:
        leakage_suite(asked_run(tmp_path), fixture_path=FIXTURE, leakage_path=LEAKAGE, wiki=wiki_refusing_h4([]), admin_password="pw", obtain=obtain)
    except RuntimeError as refused:
        assert "hub filter" in str(refused)
    else:
        raise AssertionError("not refused")


def test_every_event_type_of_the_wiki_is_read_from_its_source():
    types = event_types()

    assert "sign_in_succeeded" in types and "limit_refused" in types and "hub_access_refused" in types
    assert len(types) == len(set(types)) > 40


def test_the_outputs_are_the_decisions_the_conditions_and_each_evidence_file(tmp_path):
    write_outputs(tmp_path, {"run": "D2", "commit": "abc"}, [{"criterion": "c", "group": 4, "passed": True}],
                  {"leakage.jsonl": [{"id": "L01"}, {"id": "L02"}], "z01.json": {"passed": True}})

    assert json.loads((tmp_path / "decisions.json").read_text(encoding="utf-8"))[0]["passed"] is True
    assert (tmp_path / "leakage.jsonl").read_text(encoding="utf-8").splitlines() == ['{"id": "L01"}', '{"id": "L02"}']
    assert tomllib.loads((tmp_path / "run.toml").read_text(encoding="utf-8"))["commit"] == "abc"


def decided(args):
    return {"url": "u"}, [{"criterion": "c", "passed": True}], {"e.json": {"x": 1}}


@pytest.mark.parametrize("made_before", [True, False])
def test_a_suite_writes_what_it_decided_into_a_folder_made_before_it_or_made_once_it_has_decided(tmp_path, made_before):
    made = []

    def run_folder(runs, run, commit, day):
        made.append((runs, run, commit))
        folder = runs / f"{run}_{commit}"
        folder.mkdir()
        return folder

    args = Namespace(run="S1", command="leakage", runs=str(tmp_path))
    where = {"folder": run_folder(tmp_path, "S1", "abc", None)} if made_before else {"make_folder": run_folder}
    assert run_suite(decided, args, commit=lambda: "abc", **where) == 0

    assert made == [(tmp_path, "S1", "abc")]
    written = tmp_path / "S1_abc"
    assert tomllib.loads((written / "run.toml").read_text(encoding="utf-8"))["suite"] == "leakage"
    assert json.loads((written / "e.json").read_text(encoding="utf-8")) == {"x": 1}


def test_a_suite_that_refuses_makes_no_run_folder(tmp_path):
    def refused(args):
        raise SuiteRefused("nothing to decide")

    made = []
    args = Namespace(run="S1", command="leakage", runs=str(tmp_path))
    assert run_suite(refused, args, commit=lambda: "abc", make_folder=lambda *a: made.append(a)) == 1
    assert made == []
