"""Migration 066: repair drifted puzzle_answers rows and expected counts.

LIVE MySQL (puzzlebot_test). Executes every statement of the real
066_puzzle_answers_repair.sql file (via migrate.split_statements), on one cursor
as migrate.py does (the file uses a TEMPORARY table). The repair runs over every
puzzle in the table; assertions look only at the puzzles each test inserts, and
each test deletes them (answers cascade).
"""

import pathlib

from bot.store import mydb
from migrate import split_statements
from tests.conftest import live_hunt_id

REPAIR = pathlib.Path(__file__).resolve().parent.parent / "migrations" / "066_puzzle_answers_repair.sql"


def _insert(solution, solved=0, status=None, expected=1, confirmed=1, answers=()):
    cur = mydb.cursor()
    cur.execute(
        "INSERT INTO puzzles (hunt_id, name, solution, solved, status, expected_answers,"
        " expected_answers_confirmed) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (live_hunt_id(), "RepairTest", solution, solved, status, expected, confirmed),
    )
    pid = cur.lastrowid
    for pos, text in enumerate(answers, start=1):
        cur.execute(
            "INSERT INTO puzzle_answers (puzzle_id, answer, position) VALUES (%s, %s, %s)",
            (pid, text, pos),
        )
    cur.close()
    mydb.commit()
    return pid


def _delete(pid):
    cur = mydb.cursor()
    cur.execute("DELETE FROM puzzle_answers WHERE puzzle_id = %s", (pid,))
    cur.execute("DELETE FROM puzzles WHERE id = %s", (pid,))
    cur.close()
    mydb.commit()


def _run_repair():
    cur = mydb.cursor()
    for stmt in split_statements(REPAIR.read_text(encoding="utf-8")):
        cur.execute(stmt)
    cur.close()
    mydb.commit()


def _state(pid):
    cur = mydb.cursor()
    cur.execute("SELECT answer, position FROM puzzle_answers WHERE puzzle_id = %s ORDER BY position", (pid,))
    rows = cur.fetchall()
    cur.execute("SELECT expected_answers, expected_answers_confirmed FROM puzzles WHERE id = %s", (pid,))
    counts = cur.fetchone()
    cur.close()
    mydb.commit()
    return rows, counts


def _check(rows, want_expected, want_confirmed, **insert_kwargs):
    pid = _insert(**insert_kwargs)
    try:
        _run_repair()
        got_rows, counts = _state(pid)
        assert got_rows == rows
        assert counts == (want_expected, want_confirmed)
    finally:
        _delete(pid)


def test_repair_uppercases_legacy_rows():
    _check([("FIG", 1)], 1, 1, solution="FIG", solved=1, status="solved", answers=["fig "])


def test_repair_raises_count_on_solved_rebuild():
    _check(
        [("FIG", 1), ("LEMON", 2)], 2, 1,
        solution="FIG/LEMON", solved=1, status="solved", expected=1, answers=["FIG"],
    )


def test_repair_inserts_missing_rows():
    _check([("KIWI", 1)], 1, 1, solution="KIWI", solved=1, status="solved", expected=1)


def test_repair_lowers_count_on_solved():
    _check([("FIG", 1)], 1, 1, solution="FIG", solved=1, status="solved", expected=3, answers=["FIG"])


def test_repair_raises_count_on_unsolved():
    _check(
        [("FIG", 1)], 2, 0,
        solution="FIG", solved=0, status="partially solved", expected=1, answers=["FIG"],
    )


def test_repair_leaves_consistent_puzzles():
    _check(
        [("FIG", 1)], 3, 1,
        solution="FIG", solved=0, status="partially solved", expected=3, confirmed=1, answers=["FIG"],
    )
    _check([], 0, 1, solution="✅", solved=1, status="solved", expected=0)


def test_repair_is_rerunnable():
    pid = _insert("FIG/LEMON", 1, "solved", expected=5, answers=["fig"])
    pid2 = _insert("PEAR", 0, "partially solved", expected=1, answers=["PEAR"])
    try:
        _run_repair()
        first = (_state(pid), _state(pid2))
        _run_repair()
        assert (_state(pid), _state(pid2)) == first
        assert first[0] == ([("FIG", 1), ("LEMON", 2)], (2, 1))
        assert first[1] == ([("PEAR", 1)], (2, 0))
    finally:
        _delete(pid)
        _delete(pid2)


def test_repair_clears_rows_beside_empty_solution():
    _check(
        [], 2, 0,
        solution="", solved=0, status="unsolved", expected=2, confirmed=0, answers=["FIG"],
    )
    _check([], 0, 1, solution="✅", solved=1, status="solved", expected=1, answers=["X"])


def test_repair_solved_no_rows_default_count_becomes_zero():
    _check([], 0, 1, solution="", solved=1, status="solved", expected=1)


def test_repair_clears_rows_beside_null_solution():
    # NULL <> 'FIG' is NULL, not true: the drift check must treat a NULL
    # solution as '' or these rows survive beside a puzzle with no solution.
    _check(
        [], 2, 0,
        solution=None, solved=0, status="unsolved", expected=2, confirmed=0, answers=["FIG"],
    )
