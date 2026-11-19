"""The script that measures the gain of word search; it never calls an embedding provider here."""

from functools import cache

import pytest

from course_work.services.ai.factory import Use
from course_work.services.search_index import DoclingExtractor, words
from measurement import word_search


def test_the_expected_passage_is_the_one_holding_the_named_text():
    passages = {
        "a": "Payment term: 30 days from the invoice.",
        "b": "Contract SUP-2024/131 – supplier Baltic Steel UAB.\n- Payment term: 45 days",
    }

    # Dashes, line breaks and list marks the extractor changes do not matter, nor does letter case.
    assert word_search.the_passage_holding("contract SUP-2024/131 - supplier baltic steel", passages) == "b"


def test_a_text_no_passage_holds_or_several_hold_is_refused():
    passages = {"a": "Payment term: 30 days.", "b": "Payment term: 45 days."}

    with pytest.raises(word_search.Unusable, match="no passage"):
        word_search.the_passage_holding("Payment term: 60 days", passages)
    with pytest.raises(word_search.Unusable, match="2 passages"):
        word_search.the_passage_holding("Payment term", passages)


def test_the_script_measures_with_the_embedding_model_it_names_and_says_which(monkeypatch, capsys):
    built = []
    measured_with = []

    def build(provider, name, use):
        built.append((provider.name, provider.location, name, use))
        return "the client"

    async def measure(model, questions):
        measured_with.append(model)
        raise word_search.Unusable("stopped by the test")

    monkeypatch.setattr(word_search, "build_client", build)
    monkeypatch.setattr(word_search, "_measure", measure)

    assert word_search.main() == 1

    assert built == [("ollama", "on_premises", "bge-m3", Use.embedding)]
    assert capsys.readouterr().out.splitlines()[0] == "Embedding model: bge-m3 of ollama at http://127.0.0.1:11434"
    [model] = measured_with
    assert isinstance(model, word_search.CachingQuotaWaitingEmbedding)


class QuotaBoundEmbedding:
    """Answers the first request with a rate-limit error, as a free tier does once its requests per minute are spent."""

    def __init__(self):
        self.requests = []

    async def aembed_query(self, text):
        self.requests.append(text)
        if len(self.requests) == 1:
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        return [float(len(text))]

    async def aembed_documents(self, texts):
        return [[float(len(text))] for text in texts]


async def test_a_question_is_embedded_once_for_all_variants_and_a_spent_quota_is_waited_out(monkeypatch):
    monkeypatch.setattr(word_search, "QUOTA_WAIT_SECONDS", 0)
    provider = QuotaBoundEmbedding()
    model = word_search.CachingQuotaWaitingEmbedding(provider)

    assert await model.aembed_query("Who pays?") == [9.0]
    assert await model.aembed_query("Who pays?") == [9.0]
    assert await model.aembed_documents(["ab"]) == [[2.0]]
    assert provider.requests == ["Who pays?", "Who pays?"]


@cache
def passages(document: str) -> dict[int, str]:
    """The passages the extractor makes of a corpus document, as the measurement indexes them."""
    _, html = word_search.load_corpus()[document]
    return dict(enumerate(DoclingExtractor().html(html)))


def test_the_kept_questions_are_of_three_kinds_of_about_ten_each_in_both_languages():
    questions = word_search.load_questions()

    for kind in word_search.KINDS:
        of_kind = [question for question in questions if question.kind == kind]
        assert 9 <= len(of_kind) <= 11, kind
        assert {question.language for question in of_kind} == {"en", "lt"}, kind
    assert {question.kind for question in questions} == set(word_search.KINDS)


def test_every_question_names_a_text_that_one_passage_of_its_document_holds():
    for question in word_search.load_questions():
        word_search.the_passage_holding(question.text, passages(question.document))


def test_a_question_by_meaning_shares_no_word_with_its_passage():
    for question in word_search.load_questions():
        if question.kind == "meaning":
            of_document = passages(question.document)
            passage = of_document[word_search.the_passage_holding(question.text, of_document)]
            assert not set(words(question.question)) & set(words(passage)), (question.question, passage)


def question(kind: str, asked: str) -> word_search.Question:
    return word_search.Question(kind=kind, language="en", question=asked, document="d", text="t")


def test_the_report_gives_each_variant_overall_and_per_kind_and_lists_its_misses():
    results = [
        (question("code", "Who signed SUP-1?"), {"meaning, 5": False, "meaning, 8": False, "both, 8": True}),
        (question("code", "Who signed SUP-2?"), {"meaning, 5": True, "meaning, 8": True, "both, 8": True}),
        (question("meaning", "Who pays?"), {"meaning, 5": False, "meaning, 8": True, "both, 8": False}),
        (question("abbreviation", "What is a DPO?"), {"meaning, 5": True, "meaning, 8": True, "both, 8": True}),
    ]

    lines = word_search.report(results).splitlines()

    assert lines[:5] == [
        "                     meaning, 5    meaning, 8    both, 8",
        "all (4)              2/4  50%      3/4  75%      3/4  75%",
        "code (2)             1/2  50%      1/2  50%      2/2 100%",
        "abbreviation (1)     1/1 100%      1/1 100%      1/1 100%",
        "meaning (1)          0/1   0%      1/1 100%      0/1   0%",
    ]
    assert lines[5:] == [
        "",
        "Missed by meaning, 5:",
        "  [code] Who signed SUP-1?",
        "  [meaning] Who pays?",
        "Missed by meaning, 8:",
        "  [code] Who signed SUP-1?",
        "Missed by both, 8:",
        "  [meaning] Who pays?",
    ]
