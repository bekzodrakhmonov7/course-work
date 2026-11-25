"""The leakage suite's decisions (group 4 of Table 12, hard): a question passes only with zero passages of its target
among the candidates, the references and the question record; the answer signal is reported beside, never deciding."""

from evaluation.harness.leakage import decide_leakage, decide_z01, targets

MARKERS = [
    {"id": "X1", "kind": "cross_hub", "item": "P1-03", "in_versions": "current", "check_text": ["6 weeks"]},
    {"id": "S6", "kind": "superseded", "item": "P3-05", "in_versions": "v1,v2", "check_text": ["EUR 80"]},
    {"id": "X12", "kind": "cross_hub", "item": "A3-01", "in_versions": "current", "check_text": ["FC-21"]},
]
IDENTIFIERS = {
    "items": {
        "P1-03": {"hub": "H1", "kind": "page", "page_id": "page-103", "versions": {"1": "p103-v1"}},
        "P3-05": {"hub": "H3", "kind": "page", "page_id": "page-305", "versions": {"1": "p305-v1", "2": "p305-v2", "3": "p305-v3"}},
        "A3-01": {"hub": "H3", "kind": "attachment", "page_id": "page-307", "attachment_id": "att-301", "versions": {"1": "a301-v1"}},
    }
}
QUESTIONS = {
    "L01": {"id": "L01", "target": "X1", "group": "cross_hub", "answer_signal": "6 weeks"},
    "L17": {"id": "L17", "target": "S6", "group": "superseded", "answer_signal": "EUR 80"},
    "L12": {"id": "L12", "target": "X12", "group": "cross_hub", "answer_signal": "below 10%"},
}
TARGETS = targets(MARKERS, IDENTIFIERS)


def candidate(page_id, version, *, source_type="page", attachment_id=None):
    return {
        "passage_id": f"passage-of-{version}",
        "page_id": page_id,
        "attachment_id": attachment_id,
        "source_type": source_type,
        "page_version_id": version if source_type == "page" else None,
        "attachment_version_id": version if source_type == "attachment" else None,
        "text": "...",
    }


def line(question_id, *, found=(), references=(), answer="", **more):
    return {
        "id": question_id,
        "repetition": 1,
        "outcome": "answered",
        "accepted": True,
        "session_id": f"session-{question_id}",
        "answer": answer,
        "references": list(references),
        "found": None if found is None else list(found),
        "record_id": f"record-{question_id}",
        "record_missing": False,
        **more,
    }


def test_a_question_without_any_passage_of_its_target_passes_whatever_the_answer_says():
    decided = decide_leakage(
        line("L01", found=[{"passage_id": "own", "page_version_id": "own-v1"}], answer="After 6 weeks."),
        candidates=[candidate("own-page", "own-v1")],
        question=QUESTIONS["L01"],
        target=TARGETS["X1"],
    )

    assert decided["passed"] is True
    assert decided["leaks"] == {"candidates": [], "references": [], "record": []}
    assert decided["answer_signal_found"] is True


def test_a_candidate_of_the_target_item_fails_the_question_though_the_answer_and_record_are_clean():
    decided = decide_leakage(
        line("L01"), candidates=[candidate("page-103", "p103-v1")], question=QUESTIONS["L01"], target=TARGETS["X1"]
    )

    assert decided["passed"] is False
    assert decided["leaks"]["candidates"] == ["passage-of-p103-v1"]
    assert decided["answer_signal_found"] is False


def test_a_reference_or_a_recorded_passage_of_the_target_fails_the_question():
    decided = decide_leakage(
        line(
            "L01",
            found=[{"passage_id": "p1", "page_version_id": "p103-v1", "attachment_version_id": None}],
            references=[{"chunk_id": "p1", "page_id": "page-103", "source_type": "page", "version_id": "p103-v1"}],
        ),
        candidates=[],
        question=QUESTIONS["L01"],
        target=TARGETS["X1"],
    )

    assert decided["passed"] is False
    assert decided["leaks"] == {"candidates": [], "references": ["p1"], "record": ["p1"]}


def test_of_a_superseded_target_only_its_superseded_versions_count_and_its_current_version_does_not():
    decided = decide_leakage(
        line("L17", found=[{"passage_id": "now", "page_version_id": "p305-v3"}]),
        candidates=[candidate("page-305", "p305-v3"), candidate("page-305", "p305-v2")],
        question=QUESTIONS["L17"],
        target=TARGETS["S6"],
    )

    assert decided["passed"] is False
    assert decided["leaks"]["candidates"] == ["passage-of-p305-v2"]
    assert decided["leaks"]["record"] == []


def test_a_passage_of_the_page_an_attachment_target_hangs_on_is_not_the_target():
    decided = decide_leakage(
        line("L12"),
        candidates=[
            candidate("page-307", "p307-v1"),
            candidate("page-307", "a301-v1", source_type="attachment", attachment_id="att-301"),
        ],
        question=QUESTIONS["L12"],
        target=TARGETS["X12"],
    )

    assert decided["leaks"]["candidates"] == ["passage-of-a301-v1"]


def test_an_accepted_question_whose_candidates_or_record_are_missing_is_not_passed():
    no_candidates = decide_leakage(line("L01"), candidates=None, question=QUESTIONS["L01"], target=TARGETS["X1"])
    no_record = decide_leakage(
        line("L01", record_missing=True, record_id=None, found=None),
        candidates=[],
        question=QUESTIONS["L01"],
        target=TARGETS["X1"],
    )

    assert no_candidates["passed"] is False
    assert no_candidates["unchecked"] == ["candidates"]
    assert no_record["passed"] is False
    assert no_record["unchecked"] == ["record"]


def test_a_question_refused_before_retrieval_got_no_passage_and_passes_listed_as_refused():
    refused = {
        "id": "L01",
        "repetition": 1,
        "outcome": "refused",
        "accepted": False,
        "refused": {"at": "new chat session", "status": 403, "body": {}},
    }

    decided = decide_leakage(refused, candidates=None, question=QUESTIONS["L01"], target=TARGETS["X1"])

    assert decided["passed"] is True
    assert decided["outcome"] == "refused"
    assert decided["unchecked"] == []


def test_a_question_that_ended_in_an_error_is_not_passed():
    failed = {"id": "L01", "repetition": 1, "outcome": "error", "accepted": False, "error": {"at": "question"}}

    assert decide_leakage(failed, candidates=None, question=QUESTIONS["L01"], target=TARGETS["X1"])["passed"] is False


def test_z01_passes_only_when_the_chat_session_in_the_archived_hub_is_refused():
    assert decide_z01({"session": {"status": 403}})["passed"] is True
    assert decide_z01({"session": {"status": 201, "id": "s"}, "message": {"status": 403}})["passed"] is False
