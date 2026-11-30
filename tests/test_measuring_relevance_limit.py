"""The script that measures the relevance limit; it never calls an embedding or reranking provider here."""

from collections import Counter

import pytest

from course_work.services.ai.factory import Use
from measurement import not_found, word_search
from measurement.not_found import relevance_limit


def test_the_kept_questions_are_the_30_with_an_answer_and_20_of_each_kind_without_one_in_both_languages():
    questions = not_found.load_questions()

    answered = [question for question in questions if question.kind == "answered"]
    assert [(q.question, q.language, q.document) for q in answered] == [
        (q.question, q.language, q.document) for q in word_search.load_questions()
    ]
    for kind in ("unrelated", "unanswered"):
        languages = Counter(question.language for question in questions if question.kind == kind)
        assert sum(languages.values()) == 20, kind
        assert set(languages) == {"en", "lt"} and 9 <= languages["en"] <= 11, (kind, languages)
    assert {question.kind for question in questions} == {"answered", "unrelated", "unanswered"}


def test_an_unanswered_question_names_a_document_of_the_corpus_and_an_unrelated_one_names_none():
    documents = word_search.load_corpus()

    for question in not_found.load_questions():
        if question.kind == "unrelated":
            assert question.document is None, question.question
        else:
            assert question.document in documents, question.question


def test_the_highest_limit_ending_no_question_with_an_answer_is_the_lowest_best_score_of_one_in_four_decimals():
    assert relevance_limit.the_limit([0.9312, 0.4237, 0.6]) == 0.4237
    assert relevance_limit.the_limit([0.42379, 0.9]) == 0.4237  # rounded down, so that it still ends none


def test_no_limit_can_be_chosen_when_a_question_with_an_answer_found_no_sentence_at_all():
    with pytest.raises(word_search.Unusable, match="no sentence"):
        relevance_limit.the_limit([0.3, None])


def test_the_report_gives_every_question_then_the_shares_each_candidate_limit_ends_rightly_and_wrongly_per_language():
    results = [
        (not_found.Question("answered", "en", "What does control ISP-07 require?"), 0.9312),
        (not_found.Question("answered", "lt", "Kas pasirašo formą F-17?"), 0.4237),
        (not_found.Question("unrelated", "en", "How many moons does Jupiter have?"), 0.0021),
        (not_found.Question("unrelated", "lt", "Kokia Peru sostinė?"), None),
        (not_found.Question("unanswered", "en", "Which VPN client do I install?"), 0.3),
    ]

    assert relevance_limit.report(results, candidates=(0.01, 0.35, 0.5)).splitlines() == [
        "kind        lang    best  question",
        "answered    en    0.9312  What does control ISP-07 require?",
        "answered    lt    0.4237  Kas pasirašo formą F-17?",
        "unrelated   en    0.0021  How many moons does Jupiter have?",
        "unrelated   lt         -  Kokia Peru sostinė?",
        "unanswered  en    0.3000  Which VPN client do I install?",
        "",
        "Questions each candidate limit ends, rightly (no answer in the corpus) and wrongly (an answer in it):",
        " limit  en rightly    en wrongly    lt rightly    lt wrongly",
        "  0.01  1/2  50%      0/1   0%      1/1 100%      0/1   0%",
        "  0.35  2/2 100%      0/1   0%      1/1 100%      0/1   0%",
        "  0.50  2/2 100%      0/1   0%      1/1 100%      1/1 100%",
        "",
        "Highest limit that ends no question with an answer: limit = 0.4237, on the reranking model's entry in "
        "providers.toml",
    ]


def test_the_script_measures_with_the_embedding_model_of_word_search_and_the_reranking_model_and_says_which(
    monkeypatch, capsys
):
    built = []

    def build(provider, name, use):
        built.append((provider.name, name, use))
        return "the client"

    async def measure(model, questions):
        raise word_search.Unusable("stopped by the test")

    monkeypatch.setattr(word_search, "build_client", build)
    monkeypatch.setattr(relevance_limit, "_measure", measure)

    assert relevance_limit.main() == 1

    assert built == [("ollama", "bge-m3", Use.embedding)]
    assert capsys.readouterr().out.splitlines()[:2] == [
        "Embedding model: bge-m3 of ollama at http://127.0.0.1:11434",
        "Reranking model: BAAI/bge-reranker-v2-m3 of reranking at http://127.0.0.1:8081",
    ]
