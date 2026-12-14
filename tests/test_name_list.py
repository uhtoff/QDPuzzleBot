"""bot.core.name_list: one typed line into several names."""
import pytest

from bot.core.name_list import MAX_NAMES, split_names


def test_commas_split_trimmed_names_in_the_order_typed():
    parsed = split_names("Gamma,  Alpha ,Beta")
    assert parsed.is_list
    assert parsed.names == ["Gamma", "Alpha", "Beta"]      # typed order, not sorted
    assert parsed.repeats == []
    assert parsed.raw == "Gamma,  Alpha ,Beta"


@pytest.mark.parametrize("text", ["Alpha", "Alpha,", ", Alpha", "Alpha, ,", "", "  ", ",,"])
def test_fewer_than_two_names_is_not_a_list(text):
    """One name, exactly as typed: the caller uses `raw`, so `!p Alpha,` still
    makes "Alpha," as it always has."""
    parsed = split_names(text)
    assert not parsed.is_list
    assert parsed.names == []
    assert parsed.raw == text


def test_a_name_with_a_comma_parses_as_two_and_keeps_the_whole_line():
    """The edge offers both readings: the two names, or the raw line as one."""
    parsed = split_names("Hello, World")
    assert parsed.names == ["Hello", "World"]
    assert parsed.raw == "Hello, World"


def test_a_repeat_is_kept_once_in_its_first_spelling_and_reported():
    parsed = split_names("Alpha, Beta, alpha, BETA, Gamma, ALPHA")
    assert parsed.names == ["Alpha", "Beta", "Gamma"]
    assert parsed.repeats == ["Alpha", "Beta"]              # each once, though Alpha came three times


def test_only_repeats_of_one_name_is_not_a_list():
    assert not split_names("Alpha, alpha").is_list


def test_inner_spaces_are_collapsed():
    assert split_names("The   Big  One, Two").names == ["The Big One", "Two"]


def test_too_many_is_over_the_cap_not_at_it():
    at_cap = split_names(", ".join(f"P{i}" for i in range(MAX_NAMES)))
    over = split_names(", ".join(f"P{i}" for i in range(MAX_NAMES + 1)))
    assert len(at_cap.names) == MAX_NAMES and not at_cap.too_many
    assert over.too_many


# --- quotes keep a name together (user, 2026-12-14) ---------------------------------

def test_a_quoted_name_keeps_its_commas_in_a_list():
    parsed = split_names('"Hello, World", Alpha, "Salt, Pepper, Mustard"')
    assert parsed.names == ["Hello, World", "Alpha", "Salt, Pepper, Mustard"]


def test_one_quoted_name_with_a_comma_is_a_single_name_without_its_quotes():
    parsed = split_names('"Hello, World"')
    assert not parsed.is_list
    assert parsed.single == "Hello, World"
    assert parsed.raw == '"Hello, World"'


def test_curly_quotes_work_as_phones_type_them():
    assert split_names("\u201cHello, World\u201d, Alpha").names == ["Hello, World", "Alpha"]


@pytest.mark.parametrize("text", ['"Heroes"', '"Weird Al" Tribute', "Plain Name", "Alpha,"])
def test_quotes_that_protect_no_comma_are_ordinary_text(text):
    """As before lists existed: the name is the line exactly as typed, quotes and all."""
    parsed = split_names(text)
    assert not parsed.is_list
    assert parsed.single == text


def test_quotes_with_no_comma_inside_stay_in_the_name_within_a_list():
    assert split_names('"Heroes", Alpha').names == ['"Heroes"', "Alpha"]


def test_an_unclosed_quote_splits_as_plain_text():
    """The prompt shows the odd pieces, and still offers the whole line as one name."""
    parsed = split_names('"Hello, World, Alpha')
    assert parsed.names == ['"Hello', "World", "Alpha"]


def test_a_quote_closed_before_more_text_is_not_a_quoted_name():
    assert split_names('"Hello, World" Tour, Alpha').names == ['"Hello', 'World" Tour', "Alpha"]


def test_a_list_keeps_the_whole_line_as_its_single_reading():
    parsed = split_names('"Hello, World", Alpha')
    assert parsed.single == parsed.raw == '"Hello, World", Alpha'
