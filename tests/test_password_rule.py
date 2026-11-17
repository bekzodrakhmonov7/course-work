import socket

import pytest

from course_work.password_rule import PasswordRefused, check_password

EMAIL = "maria.petrova@example.com"
NAME = "Maria Petrova"


def refused_requirement(password: str, *, email: str = EMAIL, name: str | None = NAME) -> str:
    with pytest.raises(PasswordRefused) as refusal:
        check_password(password, email=email, name=name)
    return refusal.value.requirement


def test_a_password_of_12_and_one_of_128_characters_are_accepted():
    check_password("k" * 5 + "-v-" + "t" * 4, email=EMAIL, name=NAME)
    check_password("kv" * 64, email=EMAIL, name=NAME)


def test_a_password_of_11_characters_is_refused_as_too_short():
    assert refused_requirement("kvkvkvkvkvk") == "too_short"


def test_a_password_of_129_characters_is_refused_as_too_long():
    assert refused_requirement("kv" * 64 + "k") == "too_long"


def test_a_long_password_of_lowercase_letters_only_is_accepted():
    check_password("plainlowercaseletters", email=EMAIL, name=NAME)


@pytest.mark.parametrize("password", ["qwertyuiop123", "QwertyUiop123", "QWERTYUIOP123"])
def test_a_password_on_the_list_of_unsafe_passwords_is_refused_whatever_its_letter_case(password):
    assert refused_requirement(password) == "unsafe"


@pytest.mark.parametrize(
    "password",
    ["xx-maria.petrova@example.com-xx", "xx-MARIA.Petrova@Example.COM-xx", "river-maria.petrova-stone", "river-Maria.PETROVA-stone"],
)
def test_a_password_containing_the_email_address_or_its_part_before_the_at_sign_is_refused(password):
    assert refused_requirement(password) == "contains_email"


@pytest.mark.parametrize("password", ["river-Maria Petrova-stone", "river-maria petrova-stone", "RIVER-MARIA PETROVA-STONE"])
def test_a_password_containing_the_name_is_refused_whatever_the_letter_case(password):
    assert refused_requirement(password, email="mp@example.com") == "contains_name"


def test_the_letter_case_of_the_email_address_and_the_name_does_not_matter_either():
    assert refused_requirement("river-maria.petrova-stone", email="Maria.Petrova@Example.com") == "contains_email"
    assert refused_requirement("river-maria petrova-stone", email="mp@example.com", name="MARIA PETROVA") == "contains_name"


@pytest.mark.parametrize("password", ["mariapetrova2026!", "Petrova-and-the-river", "2026-MARIA-2026"])
def test_a_password_containing_one_word_of_the_name_is_refused(password):
    assert refused_requirement(password, email="mp@example.com") == "contains_name"


def test_a_password_containing_one_word_of_the_part_before_the_at_sign_is_refused():
    assert refused_requirement("river-petrova-stone", email="maria.petrova@example.com", name=None) == "contains_email"


def test_a_part_of_the_name_or_address_shorter_than_four_characters_is_not_looked_for():
    # "ed" and "li" are in most passwords; refusing them would refuse almost everything.
    check_password("wednesday-morning-coffee", email="ed@example.com", name="Ed Li")
    check_password("river-ann-stone-lee", email="ann.lee@example.com", name="Ann Lee")


@pytest.mark.parametrize("name", [None, "", "   "])
def test_a_person_without_a_name_is_checked_against_the_email_address_only(name):
    check_password("plainlowercaseletters", email=EMAIL, name=name)


def test_a_refusal_says_in_words_which_requirement_failed():
    with pytest.raises(PasswordRefused) as refusal:
        check_password("short", email=EMAIL, name=NAME)
    assert refusal.value.requirement == "too_short"
    assert str(refusal.value) == "The password must be at least 12 characters long"


def test_the_check_makes_no_network_request(monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("the password rule opened a socket")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)

    assert refused_requirement("qwertyuiop123") == "unsafe"
    check_password("plainlowercaseletters", email=EMAIL, name=NAME)
