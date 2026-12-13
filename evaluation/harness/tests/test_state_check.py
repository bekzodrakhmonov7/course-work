"""The state check of B1, Section 6, step 9: passages of the deleted page and of the archived hub exist, no passage of a
superseded version exists, every other item has passages of its current version."""

from evaluation.harness.state_check import LoadedItem, passage_counts, state_problems

ITEMS = [
    LoadedItem("P1-05", {1: "v1-of-p105", 2: "v2-of-p105"}),
    LoadedItem("P1-16", {1: "v1-of-p116"}, note="deleted page"),
    LoadedItem("P4-01", {1: "v1-of-p401"}, note="archived hub"),
    LoadedItem("A3-02", {1: "v1-of-a302", 2: "v2-of-a302"}),
]


def test_a_load_with_passages_of_every_current_version_only_passes():
    counts = {"v2-of-p105": 4, "v1-of-p116": 2, "v1-of-p401": 3, "v2-of-a302": 1, "of-another-hub": 9}

    assert state_problems(ITEMS, counts) == []


def test_a_missing_passage_of_the_deleted_page_fails_the_load():
    counts = {"v2-of-p105": 4, "v1-of-p401": 3, "v2-of-a302": 1}

    assert state_problems(ITEMS, counts) == ["P1-16 (deleted page): no passage of its current version v1"]


def test_a_missing_passage_of_the_archived_hub_fails_the_load():
    counts = {"v2-of-p105": 4, "v1-of-p116": 2, "v2-of-a302": 1}

    assert state_problems(ITEMS, counts) == ["P4-01 (archived hub): no passage of its current version v1"]


def test_a_passage_of_a_superseded_version_fails_the_load():
    counts = {"v1-of-p105": 1, "v2-of-p105": 4, "v1-of-p116": 2, "v1-of-p401": 3, "v2-of-a302": 1}

    assert state_problems(ITEMS, counts) == ["P1-05: 1 passage(s) of its superseded version v1"]


def test_an_item_without_passages_of_its_current_version_fails_the_load():
    counts = {"v2-of-p105": 4, "v1-of-p116": 2, "v1-of-p401": 3, "v1-of-a302": 5}

    assert state_problems(ITEMS, counts) == [
        "A3-02: 5 passage(s) of its superseded version v1",
        "A3-02: no passage of its current version v2",
    ]


def test_the_counts_are_read_from_the_output_of_psql():
    output = "page|aaa||3\nattachment||bbb|2\n\n"

    assert passage_counts(output) == {"aaa": 3, "bbb": 2}
