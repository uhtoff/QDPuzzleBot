import pytest

from bot.core.answers import AnswerTooLong
from bot.core.given import (
    GivenTooLong, TooManyGiven, duplicates, find_given, given_key, parse_given, without_duplicates,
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
