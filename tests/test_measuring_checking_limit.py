"""The script that measures the checking limit, and its pair set; it never calls the checking model here."""

import html
import re
from collections import Counter
from pathlib import Path

from course_work.services.ai.tei import ModelUnreachable
from course_work.services.rag.sentences import sentences
from measurement import checking
from measurement.checking import Pair, checking_limit

FIXTURE = Path(__file__).parent.parent / "evaluation" / "fixture"
DISTORTIONS = ("number", "negation", "obligation")


def page_text(source: str) -> str:
    """The text of every version of the fixture page `source` (as "P2-04"), its tags left out, in one line."""
    hub = f"H{source[1:].split('-')[0]}"
    texts = [path.read_text(encoding="utf-8") for path in sorted((FIXTURE / hub / "pages").glob(f"{source}.v*.html"))]
    assert texts, source
    return " ".join(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))) for text in texts)


def page_sentences(source: str) -> set[str]:
    """The sentences of the current version, the last, of the fixture page `source`: each paragraph and list item,
    its tags left out, cut as the wiki cuts a passage into sentences."""
    hub = f"H{source[1:].split('-')[0]}"
    current = sorted((FIXTURE / hub / "pages").glob(f"{source}.v*.html"))[-1].read_text(encoding="utf-8")
    blocks = re.findall(r"<(p|li)>(.*?)</\1>", current, re.DOTALL)
    return {
        sentence
        for _, block in blocks
        for sentence in sentences(" ".join(html.unescape(re.sub(r"<[^>]+>", "", block)).split()))
    }


def test_the_pair_set_holds_correct_and_distorted_pairs_of_every_kind_in_english_and_lithuanian():
    pairs = checking.load_pairs()

    kinds = Counter((pair.language, pair.kind) for pair in pairs)
    for language in ("en", "lt"):
        assert kinds[(language, "correct")] >= 10, language
        assert sum(kinds[(language, kind)] for kind in DISTORTIONS) >= 12, language
        assert all(kinds[(language, kind)] >= 3 for kind in DISTORTIONS), (language, kinds)
    assert {pair.kind for pair in pairs} == {"correct", *DISTORTIONS}


def test_every_premise_is_a_sentence_of_its_fixture_page_word_for_word_and_has_a_faithful_sentence():
    pairs = checking.load_pairs()

    for pair in pairs:
        assert pair.premise in page_text(pair.source), pair
        assert pair.hypothesis != pair.premise, pair
    faithful = {(pair.language, pair.premise) for pair in pairs if pair.kind == "correct"}
    assert {(pair.language, pair.premise) for pair in pairs} == faithful
    assert len({(pair.premise, pair.hypothesis) for pair in pairs}) == len(pairs)


def test_the_pair_set_holds_a_group_of_pairs_of_two_and_of_three_quotes_correct_and_distorted_in_both_languages():
    pairs = checking.load_pairs_of_several_quotes()

    kinds = Counter((len(pair.quotes), pair.language, pair.kind) for pair in pairs)
    assert {(quotes, language) for quotes, language, _ in kinds} == {(2, "en"), (2, "lt"), (3, "en"), (3, "lt")}
    for quotes in (2, 3):
        for language in ("en", "lt"):
            assert kinds[(quotes, language, "correct")] >= 2, (quotes, language)
            assert all(kinds[(quotes, language, kind)] >= 1 for kind in DISTORTIONS), (quotes, language, kinds)
    assert {pair.kind for pair in pairs} == {"correct", *DISTORTIONS}
    assert len({(pair.quotes, pair.hypothesis) for pair in pairs}) == len(pairs)
    assert all(type(pair) is Pair for pair in checking.load_pairs())  # the pairs of one quote are a group apart


def test_every_quote_of_a_pair_of_several_quotes_is_a_sentence_of_the_current_version_of_the_page_it_names():
    pairs = checking.load_pairs_of_several_quotes()

    for pair in pairs:
        assert len(pair.quotes) in (2, 3), pair
        assert len(set(pair.quotes)) == len(pair.quotes), pair
        for quote in pair.quotes:
            assert quote.text in page_sentences(quote.source), quote
            assert pair.hypothesis != quote.text, pair
    faithful = {pair.quotes for pair in pairs if pair.kind == "correct"}
    assert {pair.quotes for pair in pairs} == faithful
    assert any(len({quote.source for quote in pair.quotes}) > 1 for pair in pairs)  # one pair may quote two pages


def test_the_highest_limit_losing_no_correct_sentence_is_the_lowest_probability_of_one_in_four_decimals():
    assert checking_limit.the_limit([0.97, 0.6123, 0.8]) == 0.6123
    assert checking_limit.the_limit([0.61239, 0.9]) == 0.6123  # rounded down, so that it still loses none


def test_the_report_gives_every_pair_then_per_language_the_distortions_each_limit_catches_and_the_correct_it_loses():
    results = [
        (Pair("en", "P1-15", "correct", "We work in two-week sprints.", "Sprints last two weeks."), 0.97),
        (Pair("en", "P1-15", "number", "We work in two-week sprints.", "Sprints last three weeks."), 0.42),
        (Pair("en", "P1-15", "negation", "We work in two-week sprints.", "We do not work in sprints."), 0.03),
        (Pair("lt", "P2-04", "correct", "Nepanaudotos dienos neperkeliamos.", "Dienų perkelti negalima."), 0.35),
        (Pair("lt", "P2-04", "obligation", "Nepanaudotos dienos neperkeliamos.", "Dienas galima perkelti."), 0.2),
    ]

    assert checking_limit.report(results, candidates=(0.1, 0.3, 0.5)).splitlines() == [
        "kind        lang    prob  hypothesis (premise)",
        "correct     en    0.9700  Sprints last two weeks. (We work in two-week sprints.)",
        "number      en    0.4200  Sprints last three weeks. (We work in two-week sprints.)",
        "negation    en    0.0300  We do not work in sprints. (We work in two-week sprints.)",
        "correct     lt    0.3500  Dienų perkelti negalima. (Nepanaudotos dienos neperkeliamos.)",
        "obligation  lt    0.2000  Dienas galima perkelti. (Nepanaudotos dienos neperkeliamos.)",
        "",
        "Sentences each candidate limit removes: distortions caught, and correct sentences lost:",
        " limit  en caught     en lost       lt caught     lt lost",
        "  0.10  1/2  50%      0/1   0%      0/1   0%      0/1   0%",
        "  0.30  1/2  50%      0/1   0%      1/1 100%      0/1   0%",
        "  0.50  2/2 100%      0/1   0%      1/1 100%      1/1 100%",
        "",
        "Highest limit that loses no correct sentence: en 0.9700, lt 0.3500; both: limit = 0.3500, as the checking "
        "limit on the providers page",
    ]


def test_the_script_measures_with_the_checking_model_of_the_development_setup_and_says_which(monkeypatch, capsys):
    asked = []

    async def measure(model, pairs):
        asked.append((model.address, model.model, len(pairs)))
        raise ModelUnreachable("stopped by the test")

    monkeypatch.setattr(checking_limit, "_measure", measure)

    assert checking_limit.main() == 1

    assert asked == [
        ("http://127.0.0.1:8082", "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7", len(checking.load_pairs()))
    ]
    out = capsys.readouterr()
    assert out.out.splitlines()[0] == (
        "Checking model: MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7 of checking at http://127.0.0.1:8082"
    )
    assert "Nothing was measured: stopped by the test." in out.err
