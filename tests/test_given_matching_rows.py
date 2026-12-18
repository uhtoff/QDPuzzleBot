from bot.core.matching import given_answers_rows, given_minis_rows
from bot.core.sheet_location import Link
from bot.store.answer_data import AnswerData
from tests.conftest import make_puzzle, make_round


def _minis():
    split = make_puzzle(id=11, name="Split Pea")
    oxtail = make_puzzle(id=12, name="Oxtail", solved=True, solution="STEW")
    oxtail.answers = [AnswerData(id=90, answer="stew", position=1)]
    return split, oxtail


def _groups(with_oxtail):
    g1 = make_round(id=21, target_puzzle_id=11)
    g1.expected_feeding_answers, g1.expected_feeding_answers_confirmed = 2, True
    groups = {11: g1}
    if with_oxtail:
        g2 = make_round(id=22, target_puzzle_id=12)
        g2.expected_feeding_answers, g2.expected_feeding_answers_confirmed = 1, False
        groups[12] = g2
    return groups


def _given():
    rows = [("ARIEL", [21]), ("BAKER", [21, 22]), ("CAROL", [22]), ("DELTA", [])]
    return [AnswerData(id=i + 1, answer=t, position=i + 1, placements=p)
            for i, (t, p) in enumerate(rows)]


def test_given_minis_rows_without_a_group():
    rows = given_minis_rows(list(_minis()), _groups(False), _given(), lambda p: f"u{p.id}")
    assert rows == [["m:11", Link("Split Pea", "u11"), "", 2, "2", 0],
                    ["m:12", Link("Oxtail", "u12"), "STEW", 0, "", ""]]


def test_given_minis_rows_with_a_second_group():
    rows = given_minis_rows(list(_minis()), _groups(True), _given(), lambda p: f"u{p.id}")
    assert rows[1] == ["m:12", Link("Oxtail", "u12"), "STEW", 2, "1?", -1]


def test_given_minis_rows_answer_cell_and_no_link():
    split, oxtail = _minis()
    oxtail.answers = [AnswerData(id=91, answer="soup", position=2),
                      AnswerData(id=92, answer="stew", position=1)]
    assert given_minis_rows([oxtail], {}, [], None)[0][1:3] == [Link("Oxtail", None), "STEW, SOUP"]
    oxtail.answers = None
    assert given_minis_rows([oxtail], {}, [], None)[0][2] == "STEW"
    split.solution = "NOPE"
    assert given_minis_rows([split], {}, [], None)[0][2] == ""


def test_given_answers_rows_in_position_order_with_mini_names_in_mini_order():
    split, oxtail = _minis()
    groups = _groups(True)
    answers = [
        AnswerData(id=8, answer="DELTA", position=4, placements=[]),
        AnswerData(id=6, answer="mock turtle", position=2, placements=[22, 21]),
        AnswerData(id=7, answer="CAROL", position=3, placements=[], feeds_nothing=True),
        AnswerData(id=5, answer="ARIEL", position=1, placements=[21]),
    ]
    assert given_answers_rows(answers, [split, oxtail], groups) == [
        ["a:5", "ARIEL", 5, "Split Pea"],
        ["a:6", "MOCK TURTLE", 10, "Split Pea, Oxtail"],
        ["a:7", "CAROL", 5, "Feeds nothing"],
        ["a:8", "DELTA", 5, ""]]


def test_given_rows_with_no_minis_and_no_answers():
    assert given_minis_rows([], {}, _given(), None) == []
    assert given_answers_rows([], list(_minis()), {}) == []


def test_a_missing_table_is_named_in_the_solvers_words_with_what_to_do():
    from bot.core.matching import given_table_problem
    assert given_table_problem("GivenAnswers 1028591054") == (
        "The matching tab's answers table has been renamed or deleted, so it wasn't updated. "
        "Rename it back to GivenAnswers 1028591054, or delete the tab and it will be made again "
        "(notes typed on it are lost).")
    assert given_table_problem("GivenMinis 7").startswith("The matching tab's minis table ")
