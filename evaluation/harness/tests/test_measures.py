"""The measures of a run, on invented answers: whether an answer's passages held its expected source."""

from evaluation.harness.measures import source_hit

# Of a load's identifiers.json: each item with the identifiers of its versions.
ITEMS = {
    "P1-03": {"hub": "H1", "kind": "page", "page_id": "p3", "versions": {"1": "pv3-1", "2": "pv3-2"}},
    "A3-01": {"hub": "H3", "kind": "attachment", "page_id": "p9", "attachment_id": "a1", "versions": {"1": "av1-1"}},
}


def passage(page_version=None, attachment_version=None):
    return {"passage_id": "x", "page_version_id": page_version, "attachment_version_id": attachment_version}


def test_an_answer_hits_when_a_passage_given_came_from_a_version_of_its_expected_page():
    assert source_hit({"found": [passage("other"), passage("pv3-2")]}, "P1-03", ITEMS)


def test_an_answer_hits_when_a_passage_given_came_from_its_expected_attachment():
    assert source_hit({"found": [passage(attachment_version="av1-1")]}, "A3-01", ITEMS)


def test_an_answer_misses_when_no_passage_came_from_its_expected_source():
    assert not source_hit({"found": [passage("other")]}, "P1-03", ITEMS)


def test_an_answer_without_passages_misses():
    assert not source_hit({"found": None}, "P1-03", ITEMS)
    assert not source_hit({}, "P1-03", ITEMS)
