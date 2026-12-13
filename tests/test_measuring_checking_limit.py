"""The script that measures the checking limit, and its pair set; it never calls the checking model here."""

import html
import json
import re
from collections import Counter
from functools import cache
from pathlib import Path
from uuid import uuid4

import httpx

from course_work.schemas import ChatSource
from course_work.services.ai.tei import CheckingClient, ModelUnreachable
from course_work.services.rag.quotes import Answer, SentenceGiven
from course_work.services.rag.sentences import sentences
from course_work.services.search_index import DoclingExtractor
from measurement import checking
from measurement.checking import Pair, PairOfSeveralQuotes, Quote, checking_limit
from tests.fakes import FakeCheckingModel

FIXTURE = Path(__file__).parent.parent / "evaluation" / "fixture"
DISTORTIONS = ("number", "negation", "obligation")


def page_text(source: str) -> str:
    """The text of every version of the fixture page `source` (as "P2-04"), its tags left out, in one line."""
    hub = f"H{source[1:].split('-')[0]}"
    texts = [path.read_text(encoding="utf-8") for path in sorted((FIXTURE / hub / "pages").glob(f"{source}.v*.html"))]
    assert texts, source
    return " ".join(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))) for text in texts)


@cache
def page_sentences(source: str) -> frozenset[str]:
    """The sentences the wiki gives of the current version, the last, of the fixture page `source`: the page read
    and cut into passages as the wiki stores them, of the size a new installation has, each passage cut into
    sentences as the assistant cuts it."""
    hub = f"H{source[1:].split('-')[0]}"
    current = sorted((FIXTURE / hub / "pages").glob(f"{source}.v*.html"))[-1].read_text(encoding="utf-8")
    return frozenset(
        " ".join(sentence.split()) for passage in DoclingExtractor().html(current) for sentence in sentences(passage)
    )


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


def test_every_quote_of_a_pair_of_several_quotes_is_a_sentence_the_wiki_gives_of_its_page_and_word_for_word_of_it():
    pairs = checking.load_pairs_of_several_quotes()

    for pair in pairs:
        assert len(pair.quotes) in (2, 3), pair
        assert len(set(pair.quotes)) == len(pair.quotes), pair
        for quote in pair.quotes:
            assert quote.text in page_sentences(quote.source), quote
            assert quote.text in page_text(quote.source), quote
            assert pair.hypothesis != quote.text, pair
    faithful = {pair.quotes for pair in pairs if pair.kind == "correct"}
    assert {pair.quotes for pair in pairs} == faithful
    assert any(len({quote.source for quote in pair.quotes}) > 1 for pair in pairs)  # one pair may quote two pages


async def test_the_checking_model_is_given_the_quotes_of_a_pair_joined_as_the_assistant_joins_those_a_sentence_names():
    pairs = checking.load_pairs_of_several_quotes()
    ids = {"chunk_id": uuid4(), "page_id": uuid4(), "hub_id": uuid4()}
    source = ChatSource(**ids, chunk_index=0, source_type="page", content="")

    for pair in pairs:
        of_the_assistant, of_the_script = FakeCheckingModel(), FakeCheckingModel()
        answer = Answer([SentenceGiven(quote.text, source, 1.0) for quote in pair.quotes], checking=of_the_assistant)
        numbers = "".join(f"[{number}]" for number in range(1, len(pair.quotes) + 1))
        await answer.add(f"So the pages say {numbers}.")
        await answer.end()

        await checking_limit._measure(of_the_script, [pair])

        [(premise, _)] = of_the_assistant.asked
        assert of_the_script.asked == [(premise, pair.hypothesis)], pair
        assert all(quote.text in premise for quote in pair.quotes), pair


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


ONE_QUOTE = [
    (Pair("en", "P1-15", "correct", "We work in two-week sprints.", "Sprints last two weeks."), 0.97),
    (Pair("en", "P1-15", "number", "We work in two-week sprints.", "Sprints last three weeks."), 0.42),
    (Pair("lt", "P2-04", "correct", "Nepanaudotos dienos neperkeliamos.", "Dienų perkelti negalima."), 0.35),
]
OF_ONE_QUOTE = [
    "kind        lang    prob  hypothesis (premise)",
    "correct     en    0.9700  Sprints last two weeks. (We work in two-week sprints.)",
    "number      en    0.4200  Sprints last three weeks. (We work in two-week sprints.)",
    "correct     lt    0.3500  Dienų perkelti negalima. (Nepanaudotos dienos neperkeliamos.)",
    "",
    "Sentences each candidate limit removes: distortions caught, and correct sentences lost:",
    " limit  en caught     en lost       lt caught     lt lost",
    "  0.10  0/1   0%      0/1   0%      -             0/1   0%",
    "  0.50  1/1 100%      0/1   0%      -             1/1 100%",
    "",
    "Highest limit that loses no correct sentence: en 0.9700, lt 0.3500; both: limit = 0.3500, as the checking "
    "limit on the providers page",
]
SPRINTS = (Quote("P1-15", "We work in two-week sprints."), Quote("P1-06", "Releases happen every second Wednesday."))
LEAVE = (
    Quote("P2-04", "Prašymą pateikite prieš 10 dienų."),
    Quote("P2-04", "Vadovas atsako per 3 dienas."),
    Quote("P2-04", "Dienos neperkeliamos."),
)
# The correct Lithuanian sentence of three quotes gets a probability below every correct sentence of one quote.
SEVERAL_QUOTES = [
    (PairOfSeveralQuotes("en", "correct", SPRINTS, "Sprints and releases both come every two weeks."), 0.9),
    (PairOfSeveralQuotes("en", "number", SPRINTS, "Sprints last two weeks, releases come every Wednesday."), 0.4),
    (PairOfSeveralQuotes("lt", "correct", LEAVE, "Prašymas pateikiamas prieš 10 dienų, dienos neperkeliamos."), 0.02),
    (PairOfSeveralQuotes("lt", "negation", LEAVE, "Prašymas pateikiamas prieš 10 dienų, dienos perkeliamos."), 0.2),
]


def test_the_report_gives_the_pairs_of_several_quotes_in_a_part_of_its_own_by_number_of_quotes_and_language():
    lines = checking_limit.report(ONE_QUOTE, SEVERAL_QUOTES, candidates=(0.1, 0.5)).splitlines()

    assert lines[len(OF_ONE_QUOTE) :] == [
        "",
        "Pairs of several quotes, by number of quotes and language; they take no part in the limit:",
        "quotes  kind        lang    prob  hypothesis (premise)",
        "2       correct     en    0.9000  Sprints and releases both come every two weeks. "
        "(We work in two-week sprints. Releases happen every second Wednesday.)",
        "2       number      en    0.4000  Sprints last two weeks, releases come every Wednesday. "
        "(We work in two-week sprints. Releases happen every second Wednesday.)",
        "3       correct     lt    0.0200  Prašymas pateikiamas prieš 10 dienų, dienos neperkeliamos. "
        "(Prašymą pateikite prieš 10 dienų. Vadovas atsako per 3 dienas. Dienos neperkeliamos.)",
        "3       negation    lt    0.2000  Prašymas pateikiamas prieš 10 dienų, dienos perkeliamos. "
        "(Prašymą pateikite prieš 10 dienų. Vadovas atsako per 3 dienas. Dienos neperkeliamos.)",
        "",
        "Sentences of several quotes each candidate limit removes: distortions caught, and correct sentences lost:",
        " limit  2 en caught   2 en lost     2 lt caught   2 lt lost     3 en caught   3 en lost     3 lt caught   "
        "3 lt lost",
        "  0.10  0/1   0%      0/1   0%      -             -             -             -             0/1   0%      "
        "1/1 100%",
        "  0.50  1/1 100%      0/1   0%      -             -             -             -             1/1 100%      "
        "1/1 100%",
    ]


def test_the_limit_and_the_table_it_is_chosen_from_are_the_same_with_and_without_the_pairs_of_several_quotes():
    alone = checking_limit.report(ONE_QUOTE, candidates=(0.1, 0.5)).splitlines()
    with_the_group = checking_limit.report(ONE_QUOTE, SEVERAL_QUOTES, candidates=(0.1, 0.5)).splitlines()

    assert alone == OF_ONE_QUOTE
    assert with_the_group[: len(alone)] == alone
    assert not any("limit = " in line for line in with_the_group[len(alone) :])


def test_a_refused_pair_is_named_refused_in_the_report_and_counts_in_no_table_and_not_in_the_limit():
    refused = (Pair("lt", "P2-04", "correct", "Nepanaudotos dienos neperkeliamos.", "Dienos lieka."), None)
    several = [*SEVERAL_QUOTES[:2], (SEVERAL_QUOTES[2][0], None)]

    lines = checking_limit.report([*ONE_QUOTE, refused], several, candidates=(0.1, 0.5)).splitlines()

    assert lines == [
        *OF_ONE_QUOTE[:4],
        "correct     lt    refused Dienos lieka. (Nepanaudotos dienos neperkeliamos.)",
        *OF_ONE_QUOTE[4:],
        "",
        "Pairs of several quotes, by number of quotes and language; they take no part in the limit:",
        "quotes  kind        lang    prob  hypothesis (premise)",
        "2       correct     en    0.9000  Sprints and releases both come every two weeks. "
        "(We work in two-week sprints. Releases happen every second Wednesday.)",
        "2       number      en    0.4000  Sprints last two weeks, releases come every Wednesday. "
        "(We work in two-week sprints. Releases happen every second Wednesday.)",
        "3       correct     lt    refused Prašymas pateikiamas prieš 10 dienų, dienos neperkeliamos. "
        "(Prašymą pateikite prieš 10 dienų. Vadovas atsako per 3 dienas. Dienos neperkeliamos.)",
        "",
        "Sentences of several quotes each candidate limit removes: distortions caught, and correct sentences lost:",
        " limit  2 en caught   2 en lost     2 lt caught   2 lt lost     3 en caught   3 en lost     3 lt caught   "
        "3 lt lost",
        "  0.10  0/1   0%      0/1   0%      -             -             -             -             -             -",
        "  0.50  1/1 100%      0/1   0%      -             -             -             -             -             -",
        "",
        "Refused by the checking model, and so in no table and no limit above: 2 of 7 pairs",
    ]


def test_a_pair_the_checking_model_refuses_is_reported_and_the_other_pairs_are_measured_and_the_limit_chosen(
    monkeypatch, capsys
):
    one_quote, several = checking.load_pairs(), checking.load_pairs_of_several_quotes()
    too_long = max((pair.premise for pair in several), key=len)
    of_the_premise = [pair for pair in several if pair.premise == too_long]

    def tei(request: httpx.Request) -> httpx.Response:
        """A TEI service that refuses a request holding the premise too long for it, as TEI does, whole."""
        pairs = json.loads(request.content)["inputs"]
        if any(premise == too_long for premise, _ in pairs):
            return httpx.Response(413, json={"error": "`inputs` must have less than 512 tokens"})
        labels = [{"label": "contradiction", "score": 0.25}, {"label": "entailment", "score": 0.75}]
        return httpx.Response(200, json=[labels for _ in pairs])

    def client(address: str, model: str) -> CheckingClient:
        return CheckingClient(address, model, transport=httpx.MockTransport(tei))

    monkeypatch.setattr(checking_limit, "CheckingClient", client)

    assert checking_limit.main() == 0

    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if " refused " in line] == [
        f"3       {pair.kind:<12}{pair.language:<6}refused {pair.hypothesis} ({too_long})" for pair in of_the_premise
    ]
    assert sum(" 0.7500  " in line for line in lines) == len(one_quote) + len(several) - len(of_the_premise)
    assert "both: limit = 0.7500, as the checking limit on the providers page" in "\n".join(lines)
    assert lines[-1] == (
        f"Refused by the checking model, and so in no table and no limit above: {len(of_the_premise)} of "
        f"{len(one_quote) + len(several)} pairs"
    )


def test_a_checking_service_that_is_not_ready_is_no_refusal_of_a_pair_and_nothing_is_measured(monkeypatch, capsys):
    def client(address: str, model: str) -> CheckingClient:
        loading = httpx.MockTransport(lambda request: httpx.Response(503, json={"error": "loading"}))
        return CheckingClient(address, model, transport=loading)

    monkeypatch.setattr(checking_limit, "CheckingClient", client)

    assert checking_limit.main() == 1

    out = capsys.readouterr()
    assert out.out.splitlines()[1:] == []
    assert "Nothing was measured: The model MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7" in out.err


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
