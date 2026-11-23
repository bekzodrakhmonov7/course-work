"""The tuning script of the development set; it never calls an embedding provider here."""

from uuid import uuid4

from course_work.services.search_index import Found
from measurement import not_found, word_search
from measurement.tuning import KS, Asked, Passages, expected_ids, report


def test_every_passage_holding_the_words_of_the_text_is_expected_whatever_their_case_and_order():
    first, second, other = uuid4(), uuid4(), uuid4()
    passages = {
        first: "Contract SUP-2024/131 is signed with Kaunas Forklift Service UAB.",
        second: "...service UAB. Kaunas forklift: contract sup-2024/131 is signed with them",  # the overlap repeats it
        other: "Contract SUP-2025/019 is signed with CleanPro Baltic UAB.",
    }

    assert expected_ids("Contract SUP-2024/131 is signed with Kaunas Forklift Service UAB", passages) == {
        first,
        second,
    }
    assert expected_ids("signed with Vilnius Trucks", passages) == set()


def question(kind: str, text: str) -> word_search.Question:
    return word_search.Question(kind, "en", text, "supply-contracts", "irrelevant")


def asked(kind: str, text: str, hits: tuple[bool, ...], cut_apart: bool = False) -> Asked:
    return Asked(question(kind, text), cut_apart, dict(zip(KS, hits, strict=True)))


def test_the_report_gives_the_passages_the_hit_rate_of_each_k_the_misses_and_the_limit():
    results = [
        asked("code", "What does ERR-4471 mean?", (True, True, True, True)),
        asked("meaning", "How long is my paid leave?", (False, False, True, True)),
        asked("abbreviation", "Who signs the NDA?", (False, False, False, False), cut_apart=True),
    ]
    searched = [
        (not_found.Question("answered", "en", "What does ERR-4471 mean?"), Found([], nearest=0.31, by_words=True)),
        (not_found.Question("answered", "en", "How long is my paid leave?"), Found([], nearest=0.42, by_words=False)),
        (not_found.Question("unrelated", "en", "What causes the aurora?"), Found([], nearest=0.65, by_words=False)),
        (not_found.Question("unanswered", "en", "Which travel agency?"), Found([], nearest=0.47, by_words=True)),
    ]

    assert report(Passages(300, 50, 120, 812), results, searched).splitlines() == [
        "Passage size: 300 tokens, overlap 50",
        "Passages made: 120, mean length 812 characters",
        "",
        "Expected passage among the k given (questions with an answer):",
        "   k  all         code          abbreviation  meaning",
        "   3  1/3  33%    1/1 100%      0/1   0%      0/1   0%",
        "   5  1/3  33%    1/1 100%      0/1   0%      0/1   0%",
        "   8  2/3  67%    1/1 100%      0/1   0%      1/1 100%",
        "  10  2/3  67%    1/1 100%      0/1   0%      1/1 100%",
        "",
        "Text of the expected passage cut apart by this passage size (counted as missed):",
        "  [abbreviation] Who signs the NDA?",
        "",
        "Missed with k = 3:",
        "  [meaning] How long is my paid leave?",
        "",
        "Missed with k = 5:",
        "  [meaning] How long is my paid leave?",
        "",
        "Closeness limit for this passage size: 0.4200",
        "Questions it ends:",
        "  answered      0/2   0%",
        "  unrelated     1/1 100%",
        "  unanswered    0/1   0%",
    ]
