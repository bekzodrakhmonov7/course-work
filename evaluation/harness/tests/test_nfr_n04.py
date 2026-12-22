"""N04's search of the logs: what is looked for of a secret file, and how the hits are counted and reported."""

import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "nfr_n04", Path(__file__).resolve().parents[2] / "verification" / "nfr_n04.py"
)
n04 = importlib.util.module_from_spec(spec)
sys.modules["nfr_n04"] = n04  # the dataclass looks its module up
spec.loader.exec_module(n04)


def values(needles):
    return {needle.value for needle in needles}


def test_a_one_line_secret_is_looked_for_whole_and_an_empty_or_short_one_not_at_all():
    assert values(n04.needles_of_secret_file("secrets/wiki_secret", "0123456789abcdef0123\n")) == {"0123456789abcdef0123"}
    assert n04.needles_of_secret_file("secrets/smtp_password", "") == []
    assert n04.needles_of_secret_file("secrets/short", "abc\n") == []


def test_a_database_address_is_looked_for_whole_and_by_its_password_as_written_and_decoded():
    found = n04.needles_of_secret_file("secrets/database_url_api", "postgresql://wiki_api:pa%2Fssword-123456@postgres/wiki\n")
    assert values(found) == {
        "postgresql://wiki_api:pa%2Fssword-123456@postgres/wiki", "pa%2Fssword-123456", "pa/ssword-123456",
    }
    assert all("ssword-123456" not in needle.label for needle in found)


def test_a_key_is_looked_for_line_by_line_without_the_lines_every_key_has():
    pem = "-----BEGIN PRIVATE KEY-----\nMIGHAgEAMBMGByqGSM49AgEG\nCCqGSM49AwEHBG0wawIBAQQg\n-----END PRIVATE KEY-----\n"
    assert values(n04.needles_of_secret_file("secrets/internal_ca.key", pem)) == {
        "MIGHAgEAMBMGByqGSM49AgEG", "CCqGSM49AwEHBG0wawIBAQQg",
    }


def test_sentences_are_taken_without_tags_and_short_ones_left_out():
    assert n04.sentences_of("<h2>Hours</h2><p>The office is open on working days. Yes.</p>") == [
        "Hours The office is open on working days.",
    ]


def test_hits_are_counted_per_service_and_a_secret_is_never_written_out():
    needles = [
        n04.Needle("secret file", "secrets/wiki_secret (whole)", "s3cret-value-1234"),
        n04.Needle("marker", "marker word of the questions", "BRIVANTHOL"),
    ]
    logs = {"api": "x BRIVANTHOL y BRIVANTHOL", "proxy": "nothing", "worker": "s3cret-value-1234 brivanthol"}
    rows = n04.count_needles(logs, needles)
    assert rows[0]["total"] == 1 and rows[0]["services"] == {"worker": 1} and "value" not in rows[0]
    assert rows[1]["total"] == 2 and rows[1]["services"] == {"api": 2} and rows[1]["value"] == "BRIVANTHOL"
    assert n04.summary_of(rows) == {
        "secret file": {"needles": 1, "found": 1, "occurrences": 1},
        "marker": {"needles": 1, "found": 1, "occurrences": 2},
    }
