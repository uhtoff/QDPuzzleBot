import pytest

from bot.core.answers import AnswerTooLong
from bot.core.given import (
    GivenTooLong, TooManyGiven, duplicates, find_given, find_given_by_text, given_key, parse_given, split_mini_and_given, without_duplicates,
)
from bot.store.answer_data import AnswerData
from tests.conftest import make_puzzle


def _puzzle(*texts):
    p = make_puzzle()
    p.given_answers = [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]
    return p


def test_parse_lines_and_commas():
    assert parse_given("ariel\nBaker, carol\n") == ["ARIEL", "BAKER", "CAROL"]


def test_parse_messy_paste():
    assert parse_given("ariel\r\n\r\n  baker ,, carol,\n\n") == ["ARIEL", "BAKER", "CAROL"]


def test_slash_is_part_of_the_answer():
    assert parse_given("AC/DC\nB") == ["AC/DC", "B"]


def test_parse_keeps_repeats_for_the_caller_to_ask_about():
    assert parse_given("ARIEL\nARIEL") == ["ARIEL", "ARIEL"]


def test_one_item_too_long_refuses_the_paste():
    with pytest.raises(AnswerTooLong):
        parse_given("ARIEL\n" + "X" * 251)


def test_too_long_item_is_named_wherever_it_sits():
    long_item = "x" * 251
    with pytest.raises(GivenTooLong) as e:
        parse_given(f"ARIEL\n  {long_item} \nCAROL")
    assert e.value.item == "X" * 251
    assert e.value.length == 251
    assert isinstance(e.value, AnswerTooLong)


def test_too_many():
    with pytest.raises(TooManyGiven) as e:
        parse_given("\n".join(f"A{i}" for i in range(201)))
    assert e.value.count == 201


def test_exactly_the_cap_is_allowed():
    assert len(parse_given("\n".join(f"A{i}" for i in range(200)))) == 200


def test_key_ignores_case_accents_and_spacing():
    assert given_key("Café  au lait") == given_key("CAFE AU LAIT")


def test_duplicates_against_the_list_and_within_the_paste():
    assert duplicates(["ARIEL"], ["BAKER", "ariel", "CAROL", "BAKER"]) == ["ariel", "BAKER"]
    assert duplicates(["ARIEL"], ["BAKER", "CAROL"]) == []


def test_without_duplicates_keeps_first_spellings_in_order():
    assert without_duplicates(["ARIEL"], ["BAKER", "ARIEL", "CAROL", "BAKER"]) == ["BAKER", "CAROL"]
    assert without_duplicates(["ARIEL"], ["ARIEL"]) == []


def test_find_given_text_wins_over_position():
    p = _puzzle("ARIEL", "3", "BAKER")
    assert find_given(p, "3").answer == "3"
    assert find_given(p, "1").answer == "ARIEL"


def test_find_given_ambiguous_and_missing():
    p = _puzzle("ARIEL", "ARIEL")
    with pytest.raises(ValueError):
        find_given(p, "ariel")
    with pytest.raises(LookupError):
        find_given(p, "ZEBRA")
    with pytest.raises(LookupError):
        find_given(p, "9")


def _names(result):
    return (result.mini.name, result.answer.answer)


def _minis(*names):
    return [make_puzzle(id=100 + i, name=n, mini_of=1) for i, n in enumerate(names)]


def test_split_by_mini_name_and_by_number():
    p = _puzzle("ARIEL", "MOCK TURTLE")
    minis = _minis("Split Pea", "Oxtail")
    assert _names(split_mini_and_given(["oxtail", "ariel"], minis, p)) == ("Oxtail", "ARIEL")
    assert _names(split_mini_and_given(["split", "pea", "mock", "turtle"], minis, p)) == ("Split Pea", "MOCK TURTLE")
    assert _names(split_mini_and_given(["1", "ariel"], minis, p)) == ("Split Pea", "ARIEL")


def test_split_needs_both_halves():
    p = _puzzle("ARIEL", "MOCK TURTLE")
    minis = _minis("Split Pea", "Oxtail")
    assert split_mini_and_given(["oxtail", "plum"], minis, p) is None
    assert split_mini_and_given(["roundx", "ariel"], minis, p) is None
    assert split_mini_and_given(["oxtail"], minis, p) is None


def test_split_ignores_a_non_ascii_digit_instead_of_raising():
    p = _puzzle("ARIEL", "MOCK TURTLE")
    minis = _minis("Split Pea", "Oxtail")
    assert split_mini_and_given(["\u00b2", "ariel"], minis, p) is None


def test_split_a_mini_named_with_a_number_wins_over_the_number():
    p = _puzzle("ARIEL", "MOCK TURTLE")
    minis = _minis("2", "Oxtail")
    assert _names(split_mini_and_given(["2", "ariel"], minis, p)) == ("2", "ARIEL")


def test_split_longest_mini_name_wins():
    p = _puzzle("PEA SOUP", "SOUP")
    minis = _minis("Split", "Split Pea")
    assert _names(split_mini_and_given(["split", "pea", "soup"], minis, p)) == ("Split Pea", "SOUP")


def test_find_given_by_text_never_reads_a_position():
    p = _puzzle("ARIEL", "BAKER")
    with pytest.raises(LookupError):
        find_given_by_text(p, "1")
    assert find_given_by_text(p, " baker ").answer == "BAKER"


def test_split_raises_when_the_text_after_a_mini_is_on_the_list_twice():
    from bot.core.given import DuplicateGiven
    p = _puzzle("ARIEL", "ARIEL", "BAKER")
    minis = _minis("Split Pea", "Oxtail")
    with pytest.raises(DuplicateGiven) as e:
        split_mini_and_given(["oxtail", "ariel"], minis, p)
    assert e.value.text == "ARIEL"
    with pytest.raises(DuplicateGiven):
        split_mini_and_given(["2", "ariel"], minis, p)
    # Still an ordinary split for an answer that is there once, and still None
    # (the group path) when no mini is named or nothing matches at all.
    assert _names(split_mini_and_given(["oxtail", "baker"], minis, p)) == ("Oxtail", "BAKER")
    assert split_mini_and_given(["roundx", "ariel"], minis, p) is None
    assert split_mini_and_given(["oxtail", "plum"], minis, p) is None


def test_a_split_that_fits_wins_over_a_duplicate_reading():
    # "Split" + "PEA SOUP" is a duplicate reading; "Split Pea" + "SOUP" fits.
    p = _puzzle("PEA SOUP", "PEA SOUP", "SOUP")
    minis = _minis("Split", "Split Pea")
    assert _names(split_mini_and_given(["split", "pea", "soup"], minis, p)) == ("Split Pea", "SOUP")
