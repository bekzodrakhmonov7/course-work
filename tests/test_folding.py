from course_work.folding import folded


def test_case_and_the_marks_on_latin_letters_are_folded_away():
    assert folded("Įmonė ÉCOLE Straße") == "imone ecole straße"


def test_the_marks_on_other_letters_are_kept():
    assert folded("Йод ЁЛКА") == "йод ёлка"


def test_everything_but_case_and_latin_marks_is_kept_as_it_is():
    assert folded("  Wi-Fi, 2FA?  ") == "  wi-fi, 2fa?  "
