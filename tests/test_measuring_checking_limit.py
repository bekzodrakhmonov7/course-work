"""The script that measures the checking limit, and its pair set; it never calls the checking model here."""

import asyncio
import html
import json
import re
from collections import Counter
from functools import cache
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from course_work.schemas import ChatSource
from course_work.services.ai.tei import CheckingClient, ModelUnreachable
from course_work.services.rag.quotes import Answer, SentenceGiven
from course_work.services.rag.sentences import sentences
from course_work.services.search_index import DoclingExtractor
from measurement import checking
from measurement.checking import Pair, PairOfSeveralQuotes, Quote, checking_limit
from measurement.checking.checking_limit import Refused
from tests.fakes import FakeCheckingModel

FIXTURE = Path(__file__).parent.parent / "evaluation" / "fixture"
DISTORTIONS = ("number", "negation", "obligation")
# The checking model of the development setup.
MODEL = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"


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


def served(monkeypatch, tei=lambda pairs: None) -> list[list[list[str]]]:
    """Has the script ask a TEI service that answers a request with what `tei` gives of its pairs or, where that is
    None, with an entailment probability of 0.75 for each. Gives back the list that takes the pairs of every request,
    as they are asked."""
    requests: list[list[list[str]]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        pairs = json.loads(request.content)["inputs"]
        requests.append(pairs)
        labels = [{"label": "contradiction", "score": 0.25}, {"label": "entailment", "score": 0.75}]
        return tei(pairs) or httpx.Response(200, json=[labels for _ in pairs])

    def client(address: str, model: str) -> CheckingClient:
        return CheckingClient(address, model, transport=httpx.MockTransport(answer))

    monkeypatch.setattr(checking_limit, "CheckingClient", client)
    return requests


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


async def assistants_premise(pair: PairOfSeveralQuotes) -> str:
    """The premise the assistant gives the checking model for a sentence that names the quotes of `pair`, in their
    order."""
    ids = {"chunk_id": uuid4(), "page_id": uuid4(), "hub_id": uuid4()}
    source = ChatSource(**ids, chunk_index=0, source_type="page", content="")
    model = FakeCheckingModel()
    answer = Answer([SentenceGiven(quote.text, source, 1.0) for quote in pair.quotes], checking=model)
    numbers = "".join(f"[{number}]" for number in range(1, len(pair.quotes) + 1))
    await answer.add(f"So the pages say {numbers}.")
    await answer.end()
    [(premise, _)] = model.asked
    return premise


def test_the_checking_model_is_given_the_quotes_of_a_pair_joined_as_the_assistant_joins_those_a_sentence_names(
    monkeypatch,
):
    one_quote, several = checking.load_pairs(), checking.load_pairs_of_several_quotes()
    of_the_assistant = [[asyncio.run(assistants_premise(pair)), pair.hypothesis] for pair in several]
    requests = served(monkeypatch)

    assert checking_limit.main() == 0

    asked = [pair for request in requests for pair in request]
    assert asked[len(one_quote) :] == of_the_assistant
    assert all(quote.text in premise for pair, (premise, _) in zip(several, of_the_assistant) for quote in pair.quotes)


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

    assert checking_limit.report(results, (0.1, 0.3, 0.5)).splitlines() == [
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
    lines = checking_limit.report(ONE_QUOTE, (0.1, 0.5), several=SEVERAL_QUOTES).splitlines()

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
    with_the_group = checking_limit.report(ONE_QUOTE, (0.1, 0.5), several=SEVERAL_QUOTES).splitlines()

    assert alone == OF_ONE_QUOTE
    assert with_the_group[: len(alone)] == alone
    assert not any("limit = " in line for line in with_the_group[len(alone) :])


def test_a_refused_pair_is_named_refused_with_what_the_service_answered_and_counts_in_no_table_and_no_limit():
    too_long = Refused(413, '{"error":"`inputs` must have less than 512 tokens. Given: 733","error_type":"Validation"}')
    unreadable = Refused(422, '{"error":"Tokenization error","error_type":"tokenizer"}')
    refused = (Pair("lt", "P2-04", "correct", "Nepanaudotos dienos neperkeliamos.", "Dienos lieka."), unreadable)
    several = [*SEVERAL_QUOTES[:2], (SEVERAL_QUOTES[2][0], too_long)]

    lines = checking_limit.report([*ONE_QUOTE, refused], (0.1, 0.5), several=several).splitlines()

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
        "Refused by the checking model, and so in no table and no limit above: 2 of 7 pairs; what its service "
        "answered:",
        '  422 {"error":"Tokenization error","error_type":"tokenizer"}: Dienos lieka.',
        '  413 {"error":"`inputs` must have less than 512 tokens. Given: 733","error_type":"Validation"}: '
        "Prašymas pateikiamas prieš 10 dienų, dienos neperkeliamos.",
    ]


def test_a_pair_the_checking_model_refuses_is_reported_and_the_other_pairs_are_measured_and_the_limit_chosen(
    monkeypatch, capsys
):
    one_quote, several = checking.load_pairs(), checking.load_pairs_of_several_quotes()
    too_long = max((pair.premise for pair in several), key=len)
    of_the_premise = [pair for pair in several if pair.premise == too_long]

    def tei(pairs: list[list[str]]) -> httpx.Response | None:
        """Refuses a request holding the premise too long for the model, as TEI does, whole."""
        if any(premise == too_long for premise, _ in pairs):
            return httpx.Response(413, json={"error": "`inputs` must have less than 512 tokens"})

    served(monkeypatch, tei)

    assert checking_limit.main() == 0

    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if " refused " in line] == [
        f"3       {pair.kind:<12}{pair.language:<6}refused {pair.hypothesis} ({too_long})" for pair in of_the_premise
    ]
    assert sum(" 0.7500  " in line for line in lines) == len(one_quote) + len(several) - len(of_the_premise)
    assert "both: limit = 0.7500, as the checking limit on the providers page" in "\n".join(lines)
    assert lines[-1 - len(of_the_premise) :] == [
        f"Refused by the checking model, and so in no table and no limit above: {len(of_the_premise)} of "
        f"{len(one_quote) + len(several)} pairs; what its service answered:",
        *(f'  413 {{"error":"`inputs` must have less than 512 tokens"}}: {pair.hypothesis}' for pair in of_the_premise),
    ]


def test_pairs_none_of_which_is_refused_are_asked_together_in_the_requests_the_client_makes_of_them(monkeypatch):
    one_quote, several = checking.load_pairs(), checking.load_pairs_of_several_quotes()
    requests = served(monkeypatch)

    assert checking_limit.main() == 0

    def together(pairs: list) -> list[list[list[str]]]:
        """`pairs` as the checking model's client sends them: at most 32 to a request."""
        asked = [[pair.premise, pair.hypothesis] for pair in pairs]
        return [asked[start : start + 32] for start in range(0, len(asked), 32)]

    assert requests == together(one_quote) + together(several)


def test_a_checking_service_that_is_not_ready_is_no_refusal_of_a_pair_and_nothing_is_measured(monkeypatch, capsys):
    served(monkeypatch, lambda pairs: httpx.Response(503, json={"error": "loading"}))

    assert checking_limit.main() == 1

    out = capsys.readouterr()
    assert out.out.splitlines()[1:] == []
    assert f"Nothing was measured: The model {MODEL}" in out.err


@pytest.mark.parametrize("status", [401, 404, 424, 429])
def test_a_status_the_service_gives_for_another_reason_than_the_pair_is_no_refusal_and_ends_the_measurement(
    monkeypatch, capsys, status
):
    one_quote = checking.load_pairs()

    def tei(pairs: list[list[str]]) -> httpx.Response | None:
        """Answers one pair of one quote, a correct one, with `status`, as when the service has too much to do."""
        if [one_quote[0].premise, one_quote[0].hypothesis] in pairs:
            return httpx.Response(status, json={"error": "Model is overloaded", "error_type": "overloaded"})

    served(monkeypatch, tei)

    assert checking_limit.main() == 1

    out = capsys.readouterr()
    assert out.out.splitlines()[1:] == []
    assert f"Nothing was measured: The model {MODEL}" in out.err
    assert str(status) in out.err


def test_a_checking_model_that_refuses_every_pair_measured_nothing_and_the_script_says_what_its_service_answered(
    monkeypatch, capsys
):
    served(monkeypatch, lambda pairs: httpx.Response(422, json={"error": "Tokenization error"}))

    assert checking_limit.main() == 1

    out = capsys.readouterr()
    assert out.out.splitlines()[1:] == []
    assert out.err.splitlines() == [
        "Nothing was measured: the checking model refused every pair, the first with 422 "
        '{"error":"Tokenization error"}.'
    ]


def test_with_no_correct_sentence_of_one_quote_measured_the_report_says_no_limit_is_to_enter_and_the_script_fails(
    monkeypatch, capsys
):
    one_quote, several = checking.load_pairs(), checking.load_pairs_of_several_quotes()
    correct = [[pair.premise, pair.hypothesis] for pair in one_quote if pair.kind == "correct"]

    def tei(pairs: list[list[str]]) -> httpx.Response | None:
        """Refuses a request holding a correct sentence of one quote."""
        if any(pair in correct for pair in pairs):
            return httpx.Response(413, json={"error": "too long"})

    served(monkeypatch, tei)

    assert checking_limit.main() == 1

    lines = capsys.readouterr().out.splitlines()
    assert "No limit to enter: no correct sentence of one quote was measured" in lines
    assert not any("limit = " in line for line in lines)
    assert sum(" 0.7500  " in line for line in lines) == len(one_quote) + len(several) - len(correct)
    assert (
        f"Refused by the checking model, and so in no table and no limit above: {len(correct)} of "
        f"{len(one_quote) + len(several)} pairs; what its service answered:"
    ) in lines


def test_a_service_that_stops_answering_at_the_pairs_of_several_quotes_leaves_the_report_and_limit_of_one_quote(
    monkeypatch, capsys
):
    one_quote, several = checking.load_pairs(), checking.load_pairs_of_several_quotes()
    of_the_group = {pair.premise for pair in several}

    def tei(pairs: list[list[str]]) -> httpx.Response | None:
        """Answers no pair of several quotes."""
        if any(premise in of_the_group for premise, _ in pairs):
            return httpx.Response(503, json={"error": "loading"})

    served(monkeypatch, tei)

    assert checking_limit.main() == 1

    out = capsys.readouterr()
    assert out.out.splitlines()[1:] == checking_limit.report([(pair, 0.75) for pair in one_quote]).splitlines()
    assert "both: limit = 0.7500, as the checking limit on the providers page" in out.out
    assert out.err.startswith(f"The pairs of several quotes were not measured: The model {MODEL}")


def test_the_script_measures_with_the_checking_model_of_the_development_setup_and_says_which(monkeypatch, capsys):
    asked = []

    async def measure(model, pairs):
        asked.append((model.address, model.model, len(pairs)))
        raise ModelUnreachable("stopped by the test")

    monkeypatch.setattr(checking_limit, "_measure", measure)

    assert checking_limit.main() == 1

    assert asked == [
        ("http://127.0.0.1:8082", MODEL, len(checking.load_pairs()))
    ]
    out = capsys.readouterr()
    assert out.out.splitlines()[0] == f"Checking model: {MODEL} of checking at http://127.0.0.1:8082"
    assert "Nothing was measured: stopped by the test." in out.err
