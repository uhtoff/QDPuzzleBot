from bot.core.matching import MetaCount, given_count, is_overfill
from bot.store.answer_data import AnswerData
from tests.conftest import make_round


def _answers():
    g1, g2 = make_round(id=11), make_round(id=12)
    rows = [("ARIEL", [11]), ("BAKER", [11, 12]), ("CAROL", [12]), ("DELTA", [])]
    answers = [AnswerData(id=i + 1, answer=t, position=i + 1, placements=pl)
               for i, (t, pl) in enumerate(rows)]
    return g1, g2, answers


def test_given_count_counts_only_this_minis_placements():
    g1, g2, answers = _answers()
    g1.expected_feeding_answers, g1.expected_feeding_answers_confirmed = 3, True
    g2.expected_feeding_answers, g2.expected_feeding_answers_confirmed = None, True
    assert given_count(g1, answers) == MetaCount(g1.id, 2, 0, 3, True, 1)
    assert given_count(g2, answers) == MetaCount(g2.id, 2, 0, None, True, None)


def test_given_count_over_and_guess():
    g1, _, answers = _answers()
    g1.expected_feeding_answers, g1.expected_feeding_answers_confirmed = 1, False
    assert given_count(g1, answers) == MetaCount(g1.id, 2, 0, 1, False, -1)


def test_given_count_without_a_group():
    _, _, answers = _answers()
    assert given_count(None, answers) == MetaCount(0, 0, 0, None, True, None)


def test_is_overfill_applies_to_given_counts():
    assert is_overfill(MetaCount(1, 3, 0, 3, True, 0), MetaCount(1, 4, 0, 3, True, -1)) is True
