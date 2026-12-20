"""Given answers never count as the puzzle's own: every rule that reads a puzzle's
answers returns the same with them present as without."""
from bot.core.answers import (
    answer_count, answer_progress, derive_solution, is_declared, solve_shortfall,
)
from bot.store.answer_data import AnswerData
from tests.conftest import make_puzzle


def _puzzle(given):
    # Expected 3 (not 2): then PEAR makes 2 of 3, a shortfall, which a count that
    # wrongly included the two given answers (4) would hide.
    p = make_puzzle()
    p.answers = [AnswerData(id=1, answer="PLUM", position=1)]
    p.expected_answers = 3
    p.expected_answers_confirmed = True
    p.given_answers = [AnswerData(id=10 + i, answer=t, position=i + 1)
                       for i, t in enumerate(given)]
    return p


def _readings(p):
    return (answer_count(p), derive_solution(p), answer_progress(p), is_declared(p),
            solve_shortfall(p, "PEAR"))


def test_given_answers_change_nothing_the_rules_read():
    with_given = _readings(_puzzle(["ARIEL", "BAKER"]))
    without = _readings(_puzzle([]))
    assert with_given == without
    assert with_given == (1, "PLUM", "1 of 3", True, (2, 3))
