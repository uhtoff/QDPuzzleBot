"""Pure tests for split_group_and_answer -- where an unquoted group reference
ends and the answer begins in `!feeds meta_code [answer]`. No DB, no cog."""
from bot.store.tag_group_data import TagGroupData, split_group_and_answer


def _g(name, code, id=0):
    return TagGroupData(name=name, group_code=code, id=id)


def _words(text):
    """The argument words as discord.py hands them over: an unquoted first
    word as meta_code, the rest as the answer."""
    first, _, rest = text.partition(" ")
    return [first] + rest.split()


TEMPLES = [_g("Forest Temple", "FT0001", 1), _g("Ocarina Temple", "OT0002", 2)]


def test_unquoted_two_word_name_then_answer():
    s = split_group_and_answer(_words("Ocarina Temple GREY WHALE"), TEMPLES)
    assert s.status == "match"
    assert s.group is TEMPLES[1]
    assert s.answer == "GREY WHALE"


def test_unquoted_two_word_name_alone_has_no_answer():
    s = split_group_and_answer(_words("Ocarina Temple"), TEMPLES)
    assert s.status == "match"
    assert s.group is TEMPLES[1]
    assert s.answer == ""


def test_act_2_alone_is_the_group_not_answer_2():
    act2 = _g("Act 2", "AC0002", 2)
    s = split_group_and_answer(_words("Act 2"), [_g("Prologue", "PR0001", 1), act2])
    assert s.status == "match"
    assert s.group is act2
    assert s.answer == ""


def test_act_2_with_groups_act_and_act_2_is_ambiguous():
    act, act2 = _g("Act", "AC0001", 1), _g("Act 2", "AC0002", 2)
    s = split_group_and_answer(_words("Act 2"), [act, act2])
    assert s.status == "ambiguous"
    assert s.group is None
    assert s.candidates == [act, act2]


def test_code_then_answer():
    groups = [_g("Alpha Meta", "AB12CD", 1), _g("Beta", "EF34GH", 2)]
    s = split_group_and_answer(_words("ab12cd GREY WHALE"), groups)
    assert s.status == "match"
    assert s.group is groups[0]
    assert s.answer == "GREY WHALE"


def test_exact_match_beats_substring_match():
    # "Act" is exactly one group's name and a substring of the other's.
    act, act_two = _g("Act", "AC0001", 1), _g("Act Two", "AC0002", 2)
    s = split_group_and_answer(_words("Act KIWI"), [act, act_two])
    assert s.status == "match"
    assert s.group is act
    assert s.answer == "KIWI"


def test_substring_keeps_the_longest_prefix_for_a_group():
    # "Ocarina" and "Ocarina Temp" both fall inside "Ocarina Temple" only;
    # the longer prefix wins, so the answer is just GREY.
    s = split_group_and_answer(_words("Ocarina Temp GREY"), TEMPLES)
    assert s.status == "match"
    assert s.group is TEMPLES[1]
    assert s.answer == "GREY"


def test_substring_of_two_names_is_ambiguous():
    s = split_group_and_answer(_words("Temple GREY"), TEMPLES)
    assert s.status == "ambiguous"
    assert s.candidates == TEMPLES


def test_quoted_multi_word_meta_code_skips_the_search():
    # "Forest" alone would match Forest Temple; the quoted reference is
    # resolved as a whole by the caller instead.
    s = split_group_and_answer(["Ocarina Temple", "Forest"], TEMPLES)
    assert s.status == "quoted"
    assert s.group is None


def test_no_match_falls_back():
    s = split_group_and_answer(_words("ZZ99ZZ GREY WHALE"), TEMPLES)
    assert s.status == "none"
    assert s.group is None


def test_non_meta_groups_are_never_matched():
    s = split_group_and_answer(_words("Round GREY"), [_g("Round", "0", 1)])
    assert s.status == "none"


def test_no_words_falls_back():
    assert split_group_and_answer([], TEMPLES).status == "none"


def test_ambiguity_in_the_whole_text_alone_is_not_a_split_question():
    # `!feeds Red`: one word inside two names. No split point is in doubt,
    # so the caller gives resolve_group's "be more specific" reply instead.
    red = [_g("Red Meta", "RM0001", 1), _g("Red Herring", "RH0002", 2)]
    s = split_group_and_answer(_words("Red"), red)
    assert s.status == "ambiguous_whole"
    assert s.candidates == red


def test_ambiguity_across_split_points_stays_a_split_question():
    # "Red" is in both names, "Red H" only in Red Herring: Red Meta with
    # answer "H" or Red Herring with none. Quoting settles that.
    red = [_g("Red Meta", "RM0001", 1), _g("Red Herring", "RH0002", 2)]
    assert split_group_and_answer(_words("Red H"), red).status == "ambiguous"
