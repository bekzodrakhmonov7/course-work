"""The documentation and an answer are cut into sentences by the Unicode sentence-boundary rules (UAX #29), the same in
every language; a table row with its headers and a list item are one sentence each (docs/adr/0023)."""

import pytest

from course_work.services.rag.sentences import sentences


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
            "Kelionė 😀 trunka 3 d. per metus. Kitas sakinys.",
            ["Kelionė 😀 trunka 3 d. per metus.", "Kitas sakinys."],
            id="a character beyond the basic plane does not shift the ends",
        ),
        pytest.param("  \n ", [], id="nothing"),
    ],
)
def test_text_is_cut_into_sentences(text, expected):
    assert sentences(text) == expected
