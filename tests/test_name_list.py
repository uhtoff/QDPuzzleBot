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
