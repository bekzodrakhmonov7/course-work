"""The script that chooses the closeness limit; it never calls an embedding provider here."""

from collections import Counter

import pytest

from course_work.config import get_settings
from course_work.services.search_index import Found
from measurement import not_found, word_search
from measurement.not_found import closeness_limit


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


def found(nearest: float | None, by_words: bool = False) -> Found:
    """What a search over the corpus gives: only the smallest distance and whether word search found any passage."""
    return Found([], nearest=nearest, by_words=by_words)


def test_the_limit_is_the_strictest_that_ends_no_question_with_an_answer():
    # The farthest of them, 0.62, was found by words as well, so the limit does not end it whatever its distance.
    answered = [found(0.31), found(0.4237), found(0.62, by_words=True), found(0.2)]

    assert closeness_limit.the_limit(answered) == 0.4237


def test_the_limit_has_four_decimals_and_is_rounded_so_that_it_still_ends_none_of_them():
    assert closeness_limit.the_limit([found(0.42371), found(0.1)]) == 0.4238
    assert closeness_limit.the_limit([found(0.42369)]) == 0.4237
    assert closeness_limit.the_limit([found(0.5, by_words=True)]) == 0.0


def test_no_limit_can_be_chosen_when_a_question_with_an_answer_found_no_passage_at_all():
    with pytest.raises(word_search.Unusable, match="no passage"):
        closeness_limit.the_limit([found(0.3), found(None)])


def test_the_report_gives_every_question_then_the_limit_and_the_share_of_each_kind_it_ends():
    results = [
        (not_found.Question("answered", "en", "What does control ISP-07 require?"), found(0.31, by_words=True)),
        (not_found.Question("answered", "lt", "Kas pasirašo formą F-17?"), found(0.4237)),
        (not_found.Question("unrelated", "en", "How many moons does Jupiter have?"), found(0.71)),
        (not_found.Question("unanswered", "lt", "Kas sudaro pirkimų komisiją?"), found(0.39)),
        (not_found.Question("unanswered", "en", "Which VPN client do I install?"), found(0.8, by_words=True)),
    ]

    assert closeness_limit.report(results).splitlines() == [
        "kind        lang  nearest  words  ended  question",
        "answered    en     0.3100  yes           What does control ISP-07 require?",
        "answered    lt     0.4237  no            Kas pasirašo formą F-17?",
        "unrelated   en     0.7100  no     ended  How many moons does Jupiter have?",
        "unanswered  lt     0.3900  no            Kas sudaro pirkimų komisiją?",
        "unanswered  en     0.8000  yes           Which VPN client do I install?",
        "",
        "Closeness limit to enter: WIKI_AI_EMBEDDING_CLOSENESS_LIMIT=0.4237",
        "Questions it ends:",
        "  answered        0/2    0%",
        "  unrelated       1/1  100%",
        "  unanswered      0/2    0%",
    ]


@pytest.fixture
def settings(monkeypatch):
    """Lets a test set WIKI_* variables for the script; the settings are read afresh before and after."""
    get_settings.cache_clear()
    yield monkeypatch
    monkeypatch.undo()
    get_settings.cache_clear()


def test_without_an_embedding_model_the_script_stops_before_touching_any_database(settings, capsys):
    settings.setenv("WIKI_AI_EMBEDDING_PROVIDER", "")
    settings.setenv("WIKI_DATABASE_URL", "postgresql+asyncpg://nobody:nothing@127.0.0.1:1/none")

    assert closeness_limit.main() == 1

    assert capsys.readouterr().err.strip() == (
        "No embedding model is configured, so nothing was measured: "
        "set WIKI_AI_EMBEDDING_PROVIDER and WIKI_AI_EMBEDDING_MODEL (see .env.example)."
    )
