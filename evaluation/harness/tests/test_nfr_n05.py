"""N05's comparison of an export with the database, and its search for a name."""

import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "nfr_n05", Path(__file__).resolve().parents[2] / "verification" / "nfr_n05.py"
)
n05 = importlib.util.module_from_spec(spec)
sys.modules["nfr_n05"] = n05
spec.loader.exec_module(n05)

HELD = {kind: 0 for kind, _, _ in n05.KINDS} | {
    "account": 1, "sessions": 2, "memberships": 2, "chats": 1, "chat messages": 2, "records": 1,
}
EXPORT = {
    "account": {"id": "u"}, "memberships": [{}, {}], "chat_sessions": [{"messages": [{}, {}]}],
    "question_records": [{}], "page_versions": [], "attachment_versions": [],
}


def test_a_kind_the_export_has_no_key_for_is_not_complete_whatever_the_database_holds():
    rows = {row["kind"]: row for row in n05.compare(EXPORT, HELD)}
    assert rows["sessions"] == {"kind": "sessions", "export_key": "sessions", "database": 2, "export": None, "complete": False}
    assert all(row["complete"] for kind, row in rows.items() if kind != "sessions")


def test_a_kind_is_complete_only_when_the_counts_are_equal_and_messages_are_counted_over_all_chats():
    rows = {row["kind"]: row for row in n05.compare(EXPORT | {"memberships": [{}]}, HELD)}
    assert rows["memberships"]["complete"] is False
    assert rows["chat messages"]["export"] == 2


def test_a_name_is_found_in_any_letter_case_and_only_the_places_that_hold_it_are_named():
    texts = {"table users": ['{"full_name":"NORA Member"}', '{"full_name":"Bob"}'], "table hubs": ['{"name":"x"}']}
    assert n05.hits({"name": "Nora Member", "email": "n@x.example"}, texts) == {"name": {"table users": 1}, "email": {}}


ask_spec = importlib.util.spec_from_file_location(
    "nfr_n05_ask", Path(__file__).resolve().parents[2] / "verification" / "n05" / "nfr_n05_ask.py"
)
ask = importlib.util.module_from_spec(ask_spec)
ask_spec.loader.exec_module(ask)

DONE = {"type": "done", "grounded": True, "model": {"provider": "ollama", "name": "qwen3:8b", "location": "on_premises"}}


def test_an_answer_counts_only_when_an_on_premises_model_says_what_the_page_says():
    sentence = {"type": "sentence", "content": "The replacement costs 12 euros."}
    assert ask.judged([sentence, DONE])["by_the_local_model"] is True
    assert ask.judged([sentence, DONE | {"model": {"location": "cloud"}}])["by_the_local_model"] is False
    assert ask.judged([{"type": "not_found"}, DONE])["by_the_local_model"] is False


def test_only_data_lines_of_the_stream_are_events_and_a_cookie_set_empty_is_dropped():
    assert ask.events_of_lines([": ping", 'data: {"type": "done"}', ""]) == [{"type": "done"}]
    held = ask.cookies_of([("Set-Cookie", "session=abc; Path=/; HttpOnly"), ("Content-Type", "x")], {"old": "1"})
    assert held == {"old": "1", "session": "abc"}
    assert ask.cookies_of([("set-cookie", "session=; Max-Age=0")], held) == {"old": "1"}
