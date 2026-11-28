import logging

import pytest

from bot.core.answers import (
    answer_progress, derive_solution, ensure_loaded, find_answer, parse_expected,
    record_add, record_change, record_edit, record_partial, record_remove,
    record_set_expected, record_solve, record_unsolve, solve_shortfall,
    would_reopen_on_remove,
)
from bot.store.answer_data import AnswerData
from tests.conftest import make_puzzle


def state(p):
    return (p.solution, [a.answer for a in p.answers], p.expected_answers,
            p.expected_answers_confirmed, p.solved)


def test_legacy_rows_from_solution():
    # The backfill's split rules, kept only for a puzzle whose rows were never loaded.
    from bot.core.answers import _legacy_rows_from_solution
    assert _legacy_rows_from_solution(" a / b//✅ ") == ["A", "B"]
    assert _legacy_rows_from_solution(None) == []


def test_solve_fresh():
    p = make_puzzle()
    record_solve(p, "kiwi", by="Ann")
    assert state(p) == ("KIWI", ["KIWI"], 1, True, True)
    assert p.answers[0].created_by == "Ann"
    assert p.answers_dirty is True


def test_solve_appends_to_partial():
    p = make_puzzle()
    record_partial(p, "FIG")
    record_solve(p, "lemon")
    assert state(p) == ("FIG/LEMON", ["FIG", "LEMON"], 2, True, True)
    assert p.answers_dirty is True


def test_solve_typed_slash_is_one_answer():
    p = make_puzzle()
    record_solve(p, "a / b")
    assert state(p) == ("A / B", ["A / B"], 1, True, True)
    assert p.answers_dirty is True


def test_solve_with_empty_text_solves_existing_partial():
    p = make_puzzle()
    record_partial(p, "FIG")
    record_solve(p, "")
    assert state(p) == ("FIG", ["FIG"], 1, True, True)
    assert p.answers_dirty is True


def test_complete_on_unanswered():
    p = make_puzzle()
    record_solve(p, "✅")
    assert state(p) == ("✅", [], 0, True, True)
    assert p.answers_dirty is True


def test_complete_on_answered_does_not_append_tick():
    p = make_puzzle()
    record_partial(p, "FIG")
    record_solve(p, "✅")
    assert state(p) == ("FIG", ["FIG"], 1, True, True)
    assert p.answers_dirty is True


def test_partial_counts_one_more():
    p = make_puzzle()
    record_partial(p, "fig")
    assert state(p) == ("FIG", ["FIG"], 2, False, False)
    record_partial(p, "lime")
    assert state(p) == ("FIG/LIME", ["FIG", "LIME"], 3, False, False)
    assert p.answers_dirty is True


def test_partial_empty_adds_nothing():
    p = make_puzzle()
    record_partial(p, "")
    assert state(p) == ("", [], 1, True, False)
    assert p.answers_dirty is True


def test_add_to_solved():
    p = make_puzzle()
    record_solve(p, "KIWI")
    p.answers_dirty = False
    record_add(p, "pear")
    assert state(p) == ("KIWI/PEAR", ["KIWI", "PEAR"], 2, True, True)
    assert p.answers_dirty is True


def test_change_keeps_the_one_answers_id():
    p = make_puzzle(solved=True, solution="A")
    p.answers = [AnswerData(id=11, answer="A", position=1, created_by="Ann")]
    record_change(p, "a/c")
    assert [(a.id, a.answer, a.position, a.created_by) for a in p.answers] == [(11, "A/C", 1, "Ann")]
    record_change(p, "q")
    assert [a.id for a in p.answers] == [11]
    assert state(p) == ("Q", ["Q"], 1, True, True)
    assert p.answers_dirty is True


def test_unsolve_clears():
    p = make_puzzle()
    record_solve(p, "kiwi")
    p.answers_dirty = False
    record_unsolve(p)
    assert state(p) == ("", [], 1, True, False)
    assert p.answers_dirty is True


def test_ensure_loaded_from_legacy_string():
    p = make_puzzle(solved=True, solution="X/Y")
    rows = ensure_loaded(p)
    assert [(a.answer, a.position) for a in rows] == [("X", 1), ("Y", 2)]
    assert p.answers_dirty is True


def test_ensure_loaded_rows_win_on_drift(caplog):
    p = make_puzzle(solved=True, solution="FIG/LEMON")
    p.answers = [AnswerData(id=5, answer="FIG", position=1)]
    p.expected_answers = 2
    with caplog.at_level(logging.WARNING, logger="bot.core.answers"):
        record_add(p, "pear")
    assert p.solution == "FIG/PEAR"
    assert [(a.id, a.answer) for a in p.answers] == [(5, "FIG"), (0, "PEAR")]
    # The only warning is the count heal (solved with 1 of 2), not the string.
    assert [r.getMessage() for r in caplog.records] == [
        "puzzle 1: solved with 1 of 2 answers; count lowered"]
    assert p.answers_dirty is True


def test_ensure_loaded_leaves_matching_rows_alone(caplog):
    p = make_puzzle(solved=True, solution="APPLE/ PEAR")
    rows = [AnswerData(id=1, answer="APPLE", position=1),
            AnswerData(id=2, answer="PEAR", position=2)]
    p.answers = list(rows)
    with caplog.at_level(logging.WARNING):
        got = ensure_loaded(p)
    assert got[0] is rows[0] and got[1] is rows[1]
    assert p.answers_dirty is False
    assert not caplog.records


def test_invariant_holds_after_every_operation():
    p = make_puzzle()
    def refused_change():
        with pytest.raises(ValueError):
            record_change(p, "x/y")

    steps = [
        lambda: record_change(p, "x/y"),
        lambda: record_unsolve(p),
        lambda: record_partial(p, "a"),
        lambda: record_partial(p, "b"),
        lambda: record_solve(p, "c"),
        lambda: record_add(p, "d"),
        refused_change,
        lambda: record_unsolve(p),
        lambda: record_solve(p, "✅"),
        lambda: record_unsolve(p),
        lambda: record_partial(p, "a"),
        lambda: record_set_expected(p, 3, confirmed=True),
        lambda: record_add(p, "b"),
        lambda: record_set_expected(p, 2, confirmed=True),
        lambda: record_remove(p, p.answers[0].id),
        lambda: record_add(p, "e"),
        lambda: record_edit(p, p.answers[0].id, "z"),
        lambda: record_set_expected(p, 4, confirmed=True),
        refused_change,
        lambda: record_unsolve(p),
        lambda: record_partial(p, "a"),
        lambda: record_change(p, "x/y/z/w"),
    ]
    for step in steps:
        step()
        assert p.answers is not None
        assert p.solved == (len(p.answers) >= p.expected_answers)
        assert p.solution == derive_solution(p)


def full(p):
    return state(p) + (p.status,)


def test_partial_on_default_count_does_not_solve():
    p = make_puzzle()
    record_partial(p, "fig")
    assert full(p) == ("FIG", ["FIG"], 2, False, False, "partially solved")


def test_partial_meeting_declared_count_solves():
    p = make_puzzle()
    record_set_expected(p, 2, confirmed=True)
    record_partial(p, "a")
    assert full(p)[4:] == (False, "partially solved")
    record_partial(p, "b")
    assert full(p) == ("A/B", ["A", "B"], 2, True, True, "solved")


def test_partial_below_declared_count_leaves_it():
    p = make_puzzle()
    record_set_expected(p, 3, confirmed=True)
    record_partial(p, "a")
    assert full(p) == ("A", ["A"], 3, True, False, "partially solved")


def test_add_on_unsolved_solves_at_count():
    p = make_puzzle()
    record_add(p, "kiwi")
    assert full(p) == ("KIWI", ["KIWI"], 1, True, True, "solved")
    q = make_puzzle()
    record_set_expected(q, 2, confirmed=True)
    record_add(q, "a")
    assert full(q)[3:] == (True, False, "partially solved")


def test_set_expected_lower_solves_raise_reopens():
    p = make_puzzle()
    record_set_expected(p, 3, confirmed=True)
    record_partial(p, "a")
    record_partial(p, "b")
    assert p.solved is False
    record_set_expected(p, 2, confirmed=True)
    assert (p.solved, p.status) == (True, "solved")
    record_set_expected(p, 3, confirmed=True)
    assert (p.solved, p.status) == (False, "partially solved")
    assert [a.answer for a in p.answers] == ["A", "B"]


def test_remove_on_solved_keeps_count_and_reopens():
    p = make_puzzle()
    record_partial(p, "a")
    record_solve(p, "b")
    p.answers[0].id, p.answers[1].id = 1, 2
    record_remove(p, 2)
    assert full(p) == ("A", ["A"], 2, True, False, "partially solved")


def test_remove_last_answer_of_solved_reopens_empty():
    p = make_puzzle()
    record_solve(p, "kiwi")
    p.answers[0].id = 7
    record_remove(p, 7)
    assert full(p) == ("", [], 1, True, False, "unsolved")


def test_remove_on_unsolved_keeps_count_and_status_falls_back():
    p = make_puzzle()
    record_set_expected(p, 3, confirmed=True)
    record_partial(p, "a")
    p.answers[0].id = 5
    record_remove(p, 5)
    assert full(p)[2:] == (3, True, False, "unsolved")
    with pytest.raises(LookupError):
        record_remove(p, 99)


def test_edit_one_keeps_id():
    p = make_puzzle(solved=True, solution="A/B")
    p.answers = [AnswerData(id=11, answer="A", position=1),
                 AnswerData(id=12, answer="B", position=2)]
    p.expected_answers = 2
    record_edit(p, 12, "c")
    assert [a.answer for a in p.answers] == ["A", "C"]
    assert [a.id for a in p.answers] == [11, 12]
    assert p.solution == "A/C"
    record_edit(p, 12, "x/y")          # a '/' is part of the one answer
    assert [(a.id, a.answer) for a in p.answers] == [(11, "A"), (12, "X/Y")]
    with pytest.raises(ValueError):
        record_edit(p, 12, " ")


def test_find_answer_text_then_position():
    p = make_puzzle(solved=True, solution="2/PEAR")
    p.expected_answers = 2
    assert find_answer(p, "2").answer == "2"
    assert find_answer(p, "pear").answer == "PEAR"
    q = make_puzzle(solved=True, solution="A/B")
    q.expected_answers = 2
    assert find_answer(q, "2").answer == "B"
    d = make_puzzle(solved=True, solution="A/A")
    d.expected_answers = 2
    with pytest.raises(ValueError):
        find_answer(d, "a")
    with pytest.raises(LookupError):
        find_answer(q, "zzz")


def test_solve_shortfall():
    p = make_puzzle()
    assert solve_shortfall(p, "a") is None
    record_set_expected(p, 3, confirmed=True)
    record_partial(p, "a")
    assert solve_shortfall(p, "b") == (2, 3)
    assert solve_shortfall(p, "✅") is None
    assert solve_shortfall(p, "b/c") == (2, 3)      # one answer, '/' and all
    g = make_puzzle()
    record_set_expected(g, 3, confirmed=False)
    assert solve_shortfall(g, "a") is None


def test_parse_expected():
    assert parse_expected("3") == (3, True)
    assert parse_expected("3?") == (3, False)
    assert parse_expected(" 3 ? ") == (3, False)
    for bad in ("0", "51", "x", ""):
        with pytest.raises(ValueError):
            parse_expected(bad)


def test_ensure_loaded_heals_count_from_solved_flag(caplog):
    p = make_puzzle(solved=False, solution="X")
    p.answers = [AnswerData(id=1, answer="X", position=1)]
    p.expected_answers = 1
    with caplog.at_level(logging.WARNING, logger="bot.core.answers"):
        ensure_loaded(p)
    assert (p.expected_answers, p.expected_answers_confirmed, p.solved) == (2, False, False)
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    assert p.answers_dirty is True
    q = make_puzzle(solved=True, solution="X")
    q.answers = [AnswerData(id=1, answer="X", position=1)]
    q.expected_answers = 3
    ensure_loaded(q)
    assert (q.expected_answers, q.solved) == (1, True)


def test_answer_progress():
    p = make_puzzle()
    assert answer_progress(p) is None
    record_solve(p, "kiwi")
    assert answer_progress(p) is None
    c = make_puzzle()
    record_solve(c, "✅")
    assert answer_progress(c) is None
    q = make_puzzle()
    record_partial(q, "a")
    assert answer_progress(q) == "1 of 2?"
    r = make_puzzle()
    record_set_expected(r, 3, confirmed=True)
    assert answer_progress(r) == "0 of 3"


def test_change_on_unsolved_keeps_count_and_derives_solved():
    p = make_puzzle()
    record_set_expected(p, 3, confirmed=True)
    record_partial(p, "a")
    record_change(p, "x/y")
    assert full(p) == ("X/Y", ["X/Y"], 3, True, False, "partially solved")
    record_set_expected(p, 1, confirmed=True)
    record_unsolve(p)
    record_change(p, "x/y/z")              # no answers, count 1: one answer meets it
    assert full(p) == ("X/Y/Z", ["X/Y/Z"], 1, True, True, "solved")


def test_would_reopen_on_remove():
    def solved(texts, expected, *, rows=True):
        p = make_puzzle(solved=True, solution="/".join(texts), status="solved")
        p.answers = ([AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]
                     if rows else None)
        p.expected_answers = expected
        return p

    assert would_reopen_on_remove(solved(["A", "B"], 2)) is True      # 1 of 2 left
    assert would_reopen_on_remove(solved(["A"], 1)) is True           # the last answer
    assert would_reopen_on_remove(solved(["A", "B", "C"], 2)) is False  # 2 of 2 left
    unsolved = make_puzzle(solved=False, solution="A/B", status="partially solved")
    unsolved.answers = [AnswerData(id=1, answer="A", position=1),
                        AnswerData(id=2, answer="B", position=2)]
    unsolved.expected_answers = 3
    assert would_reopen_on_remove(unsolved) is False
    complete = make_puzzle(solved=True, solution="✅", status="solved")   # nothing to remove
    complete.answers, complete.expected_answers = [], 0
    assert would_reopen_on_remove(complete) is False

    # Not loaded: counts the solution string, and stays pure.
    legacy = solved(["A", "B"], 2, rows=False)
    assert would_reopen_on_remove(legacy) is True
    assert legacy.answers is None and legacy.answers_dirty is False
    assert would_reopen_on_remove(solved(["A", "B", "C"], 2, rows=False)) is False


# ---------------------------------------------------------------- one entry, one answer
# User decision 2026-11-26: a '/' typed in an answer is part of that answer;
# several answers come only from separate entries. The rows are the truth and
# puzzle.solution is derived from them, never split back.

def _rows(*texts):
    return [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]


def test_normalize_answer_keeps_slashes():
    from bot.core.answers import normalize_answer
    assert normalize_answer(" ac/dc ") == "AC/DC"
    assert normalize_answer(" a / b ") == "A / B"
    assert normalize_answer("") == ""
    assert normalize_answer(None) == ""


def test_solve_with_a_slash_is_one_answer():
    p = make_puzzle()
    record_solve(p, "ac/dc")
    assert state(p) == ("AC/DC", ["AC/DC"], 1, True, True)


def test_partial_then_solve_makes_two_answers():
    p = make_puzzle()
    record_partial(p, "ac")
    record_solve(p, "dc")
    assert state(p) == ("AC/DC", ["AC", "DC"], 2, True, True)


def test_add_with_a_slash_is_one_answer():
    p = make_puzzle()
    record_solve(p, "x")
    record_add(p, "1/2")
    assert state(p) == ("X / 1/2", ["X", "1/2"], 2, True, True)


def test_partial_with_a_slash_is_one_answer():
    p = make_puzzle()
    record_partial(p, "n/a")
    assert state(p) == ("N/A", ["N/A"], 2, False, False)


def test_edit_to_a_slash_answer_is_one_row():
    p = make_puzzle(solved=True, solution="A/B", status="solved")
    p.answers = _rows("A", "B")
    p.expected_answers = 2
    record_edit(p, 2, "n/a")
    assert [(a.id, a.answer) for a in p.answers] == [(1, "A"), (2, "N/A")]
    assert p.solution == "A / N/A"
    with pytest.raises(ValueError):
        record_edit(p, 2, "  ")


def test_change_on_one_answer_replaces_it_with_a_slash_answer():
    p = make_puzzle(solved=True, solution="KIWI", status="solved")
    p.answers = [AnswerData(id=11, answer="KIWI", position=1, created_by="Ann")]
    record_change(p, "x/y")
    assert [(a.id, a.answer, a.position, a.created_by) for a in p.answers] == [(11, "X/Y", 1, "Ann")]
    assert state(p) == ("X/Y", ["X/Y"], 1, True, True)


def test_change_on_no_answers_adds_one():
    p = make_puzzle(solved=False, solution="", status="")
    p.answers = []
    record_change(p, "x/y")
    assert state(p) == ("X/Y", ["X/Y"], 1, True, True)


def test_change_on_two_answers_refuses_and_changes_nothing():
    p = make_puzzle(solved=True, solution="A/B", status="solved")
    p.answers = _rows("A", "B")
    p.expected_answers = 2
    with pytest.raises(ValueError):
        record_change(p, "c")
    assert state(p) == ("A/B", ["A", "B"], 2, True, True)
    assert [a.id for a in p.answers] == [1, 2]
    assert p.answers_dirty is False


def test_hydrated_slash_answer_stays_one_row_through_every_write(caplog):
    # THE regression: rows ["AC/DC"] with the derived solution "AC/DC" must
    # never be re-split by ensure_loaded or any record_*.
    p = make_puzzle(solved=True, solution="AC/DC", status="solved")
    p.answers = _rows("AC/DC")
    with caplog.at_level(logging.WARNING, logger="bot.core.answers"):
        assert [a.answer for a in ensure_loaded(p)] == ["AC/DC"]
        record_set_expected(p, 1, confirmed=True)
        assert state(p) == ("AC/DC", ["AC/DC"], 1, True, True)
        record_add(p, "x")
        assert state(p) == ("AC/DC / X", ["AC/DC", "X"], 2, True, True)
        record_remove(p, p.answers[1].id)
        assert [a.answer for a in p.answers] == ["AC/DC"]
        record_edit(p, 1, "ac/dc")
        assert [(a.id, a.answer) for a in p.answers] == [(1, "AC/DC")]
    assert not caplog.records


def test_rows_win_on_drift_without_a_warning(caplog):
    p = make_puzzle(solved=True, solution="A/B", status="solved")
    p.answers = _rows("A")
    with caplog.at_level(logging.WARNING, logger="bot.core.answers"):
        assert [a.answer for a in ensure_loaded(p)] == ["A"]
        record_add(p, "c")
    assert state(p) == ("A/C", ["A", "C"], 2, True, True)
    assert not caplog.records


def test_unloaded_puzzle_builds_legacy_rows_and_warns(caplog):
    # answers None never comes from the store (every DB load hydrates); the
    # in-memory fallback applies the backfill's split rules and says so.
    p = make_puzzle(solved=True, solution="X / Y/", status="solved")
    p.expected_answers = 2
    with caplog.at_level(logging.WARNING, logger="bot.core.answers"):
        rows = ensure_loaded(p)
    assert [(a.answer, a.position) for a in rows] == [("X", 1), ("Y", 2)]
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_unloaded_listed_slash_answer_stays_whole():
    spacewalk = bytes.fromhex("282FE29795E383AEE29795292F").decode("utf-8")
    p = make_puzzle(solved=True, solution=spacewalk, status="solved")
    assert [a.answer for a in ensure_loaded(p)] == [spacewalk]


def test_answer_count_counts_rows_and_stays_pure():
    from bot.core.answers import answer_count
    p = make_puzzle(solved=True, solution="A/B", status="solved")
    p.answers = _rows("A/B")
    assert answer_count(p) == 1
    legacy = make_puzzle(solved=True, solution="A/B", status="solved")
    assert answer_count(legacy) == 2
    assert legacy.answers is None and legacy.answers_dirty is False
    empty = make_puzzle(solved=True, solution="A/B", status="solved")
    empty.answers = []
    assert answer_count(empty) == 0


def test_solve_shortfall_counts_rows_and_one_typed_answer():
    p = make_puzzle(solved=False, solution="A/B", status="partially solved")
    p.answers = _rows("A/B")
    p.expected_answers, p.expected_answers_confirmed = 3, True
    assert solve_shortfall(p, "c/d") == (2, 3)
    assert solve_shortfall(p, "") == (1, 3)


def test_would_reopen_counts_rows_not_the_string():
    p = make_puzzle(solved=True, solution="A/B", status="solved")
    p.answers = _rows("A/B")
    p.expected_answers = 1
    assert would_reopen_on_remove(p) is True     # one row: taking it back reopens
    q = make_puzzle(solved=True, solution="A/B", status="solved")
    q.answers = []
    q.expected_answers = 2   # inconsistent on purpose: only the rows may count
    assert would_reopen_on_remove(q) is False    # no rows: nothing to take back


def test_derive_solution_spaces_the_separator_only_when_an_answer_has_a_slash():
    # User, 2026-11-26: FIG/APPLE + PEAR must not look like FIG + APPLE + PEAR.
    def solution_of(texts):
        p = make_puzzle(solved=True)
        p.answers = [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]
        return derive_solution(p)
    assert solution_of(["FIG/APPLE", "PEAR"]) == "FIG/APPLE / PEAR"
    assert solution_of(["FIG", "APPLE", "PEAR"]) == "FIG/APPLE/PEAR"
    assert solution_of(["AC/DC"]) == "AC/DC"


@pytest.mark.parametrize("n, text", [
    (1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (10, "10th"),
    (11, "11th"), (12, "12th"), (13, "13th"), (14, "14th"),
    (21, "21st"), (22, "22nd"), (23, "23rd"), (24, "24th"),
    (101, "101st"), (111, "111th"), (112, "112th"), (113, "113th"), (122, "122nd"),
])
def test_ordinal(n, text):
    from bot.core.answers import ordinal
    assert ordinal(n) == text
