"""The documentation and an answer are cut into sentences by the Unicode sentence-boundary rules (UAX #29), the same in
every language; a table row with its headers and a list item are one sentence each, and the quote numbers written
after a sentence's end, with or without a space, stay with that sentence (docs/adr/0023). Through the cut's own two
functions: the cut of a whole text, and the cut of an answer as it arrives."""

import pytest

from course_work.services.rag.sentences import complete_sentences, sentences


@pytest.mark.parametrize(
    "text, expected",
    [
        pytest.param(
            "The office opens at 9:00. It closes at 17:30! Is parking free? Yes.",
            ["The office opens at 9:00.", "It closes at 17:30!", "Is parking free?", "Yes."],
            id="english",
        ),
        pytest.param(
            "Biuras atidaromas 9 val. ryte. Atostogų prašymą pateikite per savitarnos portalą. Ar galima dirbti nuotoliu?",
            ["Biuras atidaromas 9 val. ryte.", "Atostogų prašymą pateikite per savitarnos portalą.", "Ar galima dirbti nuotoliu?"],
            id="lithuanian",
        ),
        pytest.param(
            "Use version 3.12.7 of Python, e.g. for services. Šeštadienį, pvz. per šventes, biuras uždarytas.",
            ["Use version 3.12.7 of Python, e.g. for services.", "Šeštadienį, pvz. per šventes, biuras uždarytas."],
            id="decimals and abbreviations before a lowercase word",
        ),
        pytest.param(
            'He said "Leave by noon." Then he left.',
            ['He said "Leave by noon."', "Then he left."],
            id="closing quotation mark",
        ),
        pytest.param(
            "Bring these:\n- a passport;\n- a bank card\n1. Sign the form\n2. Hand it in",
            ["Bring these:", "- a passport;", "- a bank card", "1. Sign the form", "2. Hand it in"],
            id="list items",
        ),
        pytest.param(
            "Tools are listed below. python, Version = 3.12.7. python, Used for = services. python, Notes = . "
            "node, Version = 22.11.0. node, Used for = the frontend.",
            [
                "Tools are listed below.",
                "python, Version = 3.12.7. python, Used for = services. python, Notes = .",
                "node, Version = 22.11.0. node, Used for = the frontend.",
            ],
            id="table rows with their headers",
        ),
        pytest.param(
            "Leave is 10 days. [1] Ask your manager [2][3]. Then wait.",
            ["Leave is 10 days. [1]", "Ask your manager [2][3].", "Then wait."],
            id="quote numbers after the full stop stay with their sentence",
        ),
        pytest.param(
            "Leave is 10 days [1], or, e.g.[2] for a move, 12 [3]. Then wait.",
            ["Leave is 10 days [1], or, e.g.[2] for a move, 12 [3].", "Then wait."],
            id="quote numbers inside a sentence and before the full stop do not end it",
        ),
        pytest.param(
            "It cannot be extended; request it again if needed.[1]",
            ["It cannot be extended; request it again if needed.[1]"],
            id="a quote number right after the full stop stays with its sentence",
        ),
        pytest.param(
            "Leave is 10 days![2][3] Then wait.",
            ["Leave is 10 days![2][3]", "Then wait."],
            id="several quote numbers right after an exclamation mark stay with their sentence",
        ),
        pytest.param(
            "Prašymas pateikiamas per 5 minučių.[1] Jo pratęsti negalima.[2]",
            ["Prašymas pateikiamas per 5 minučių.[1]", "Jo pratęsti negalima.[2]"],
            id="lithuanian sentences, each with the quote number right after its full stop",
        ),
        pytest.param(
            "First sentence.[1] Second sentence.[2]",
            ["First sentence.[1]", "Second sentence.[2]"],
            id="two sentences one after the other, each with the quote number right after its full stop",
        ),
        pytest.param(
            'He said "Leave by noon."[1] Is parking free?[2]\n- Yes.[3]\n- Ask.[4]',
            ['He said "Leave by noon."[1]', "Is parking free?[2]", "- Yes.[3]", "- Ask.[4]"],
            id="quote numbers right after a closing quotation mark, a question mark and a list item's full stop",
        ),
        pytest.param(
            "The list ends.[see below] The next ends.[See below] The last ends.[",
            ["The list ends.[see below] The next ends.[", "See below] The last ends.["],
            id="a bracket right after the full stop that holds no quote number is cut by the rules alone",
        ),
        pytest.param(
            "The list ends.[12a] Next one. It ends.[] Then.[ 1] The last ends.[1",
            ["The list ends.[12a] Next one.", "It ends.[]", "Then.[", "1] The last ends.[", "1"],
            id="a bracket right after the full stop that is no whole quote number is cut by the rules alone",
        ),
        pytest.param(
            "Kelionė 😀 trunka 3 d. per metus. Kitas sakinys.",
            ["Kelionė 😀 trunka 3 d. per metus.", "Kitas sakinys."],
            id="a character beyond the basic plane does not shift the ends",
        ),
        pytest.param("  \n ", [], id="nothing"),
    ],
)
def test_text_is_cut_into_sentences(text, expected):
    assert sentences(text) == expected


# ---------- an answer as it arrives ----------


def arriving(answer: str, at_a_time: int = 1) -> list[str]:
    """The sentences given out as whole while `answer` arrives `at_a_time` characters at a time, then at its end."""
    whole, held = [], ""
    for start in range(0, len(answer), at_a_time):
        given_out, held = complete_sentences(held + answer[start : start + at_a_time])
        whole += given_out
    given_out, held = complete_sentences(held, final=True)
    return whole + given_out


@pytest.mark.parametrize(
    "arrived",
    [
        "Request it again if needed.[",
        "Request it again if needed.[1",
        "Request it again if needed.[1]",
        "Request it again if needed.[1][",
        "Request it again if needed.[1][2",
        "Request it again if needed.[1][2] ",
    ],
)
def test_a_sentence_is_not_given_out_while_quote_numbers_right_after_its_end_may_still_be_arriving(arrived):
    assert complete_sentences(arrived) == ([], arrived)


@pytest.mark.parametrize(
    "arrived, whole, held",
    [
        ("Request it again if needed.[1] It", ["Request it again if needed.[1]"], "It"),
        ("Leave is 10 days![2][3] Then wait", ["Leave is 10 days![2][3]"], "Then wait"),
        ("Leave is 10 days.[1]\nAsk", ["Leave is 10 days.[1]"], "Ask"),
    ],
)
def test_a_sentence_is_given_out_with_the_quote_numbers_right_after_its_end_once_they_are_whole(arrived, whole, held):
    assert complete_sentences(arrived) == (whole, held)


def test_an_answer_that_ends_with_a_quote_number_right_after_the_full_stop_gives_out_that_sentence_whole():
    assert complete_sentences("Request it again if needed.[1]", final=True) == (["Request it again if needed.[1]"], "")


@pytest.mark.parametrize("at_a_time", [1, 3, 7])
@pytest.mark.parametrize(
    "answer, expected",
    [
        pytest.param(
            "First sentence.[1] Second sentence.[2]",
            ["First sentence.[1]", "Second sentence.[2]"],
            id="right after each full stop",
        ),
        pytest.param(
            "Prašymas pateikiamas per 5 minučių.[1] Jo pratęsti negalima![2][3]",
            ["Prašymas pateikiamas per 5 minučių.[1]", "Jo pratęsti negalima![2][3]"],
            id="lithuanian, several right after an exclamation mark",
        ),
        pytest.param(
            "Leave is 10 days. [1] Ask your manager [2][3]. Then wait.[4]",
            ["Leave is 10 days. [1]", "Ask your manager [2][3].", "Then wait.[4]"],
            id="after a space, before the full stop and right after it",
        ),
        pytest.param(
            "The list ends.[see below] The next ends.[See below] It ends.[12a] Next one. The last ends.[",
            ["The list ends.[see below] The next ends.[", "See below] It ends.[12a] Next one.", "The last ends.["],
            id="brackets that hold no quote number",
        ),
    ],
)
def test_an_answer_arriving_piece_by_piece_gives_out_each_sentence_with_the_quote_numbers_after_its_end(
    answer, expected, at_a_time
):
    assert arriving(answer, at_a_time) == expected
