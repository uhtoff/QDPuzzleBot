"""Which clue targets are refused: a mini, and a mini's own parent."""
from bot.core.refusals import MINI_REFUSALS, evidence_target_refusal
from tests.conftest import make_puzzle

PARENT = make_puzzle(id=1, name="Parent")
MINI_ONE = make_puzzle(id=2, name="Mini One", mini_of=1)
MINI_TWO = make_puzzle(id=3, name="Mini Two", mini_of=1)
LONE = make_puzzle(id=4, name="Lone")


def test_a_mini_as_target_is_refused():
    assert evidence_target_refusal(LONE, MINI_ONE) == "mini_as_target"


def test_a_minis_clue_on_its_parent_is_refused():
    assert evidence_target_refusal(MINI_TWO, PARENT) == "mini_clue_on_parent"


def test_a_minis_clue_on_an_unrelated_puzzle_is_allowed():
    assert evidence_target_refusal(MINI_TWO, LONE) is None


def test_the_parents_own_clue_on_itself_is_allowed():
    assert evidence_target_refusal(PARENT, PARENT) is None


def test_a_missing_source_or_target_is_allowed():
    assert evidence_target_refusal(None, PARENT) is None
    assert evidence_target_refusal(MINI_TWO, None) is None
    assert evidence_target_refusal(None, None) is None


def test_a_mini_target_wins_over_the_sibling_rule():
    assert evidence_target_refusal(MINI_TWO, MINI_ONE) == "mini_as_target"


def test_a_sourceless_clue_cannot_target_a_mini():
    assert evidence_target_refusal(None, MINI_ONE) == "mini_as_target"


def test_both_codes_have_their_sentence():
    assert MINI_REFUSALS["mini_as_target"] == (
        "A mini can't be a clue's target. Use the puzzle it belongs to.")
    assert MINI_REFUSALS["mini_clue_on_parent"] == (
        "A mini's clue already counts as its puzzle's own, "
        "so it can't be assigned to that puzzle.")
