"""Migration 066: repair drifted puzzle_answers rows and expected counts.

LIVE MySQL (puzzlebot_test). Executes every statement of the real
066_puzzle_answers_repair.sql file (via migrate.split_statements), on one cursor
as migrate.py does (the file uses a TEMPORARY table). Each statement is scoped
to the puzzles the test inserts (_scope), so the suite never rewrites other rows
in puzzlebot_test: since 070, rebuilding a puzzle's answer rows cascade-deletes
its placements. Each test deletes its puzzles (answers cascade).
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


# Statements that touch only the TEMPORARY table, or rows already chosen through
# it, run as written; every other statement gets the test's puzzle ids appended
# to its top-level WHERE.
_UNSCOPED_PREFIXES = (
    "CREATE TEMPORARY TABLE",
    "DELETE FROM `repair_066`",
    "DELETE a FROM `puzzle_answers` a JOIN `repair_066`",
    "DROP TEMPORARY TABLE",
)


def _scope(stmt, ids):
    if stmt.startswith(_UNSCOPED_PREFIXES):
        return stmt
    id_list = ", ".join(str(int(i)) for i in ids)
    if stmt.startswith("UPDATE `puzzle_answers`"):
        column = "`puzzle_id`"
    elif ") f\nWHERE f.frag" in stmt:
        column = "f.id"
    else:
        column = "p.id"
    assert "WHERE" in stmt, stmt
    return f"{stmt} AND {column} IN ({id_list})"


def _run_repair(*ids):
    assert ids, "scope the repair to the test's own puzzles"
    cur = mydb.cursor()
    for stmt in split_statements(REPAIR.read_text(encoding="utf-8")):
        cur.execute(_scope(stmt, ids))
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
        _run_repair(pid)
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


def test_repair_leaves_puzzles_outside_its_scope_alone():
    # Both puzzles have drifted; only the one in scope may be repaired.
    pid = _insert("FIG", 1, "solved", expected=3, answers=["fig "])
    other = _insert("KIWI", 1, "solved", expected=3, answers=["kiwi "])
    try:
        before = (_rows_with_ids(other), _state(other)[1])
        _run_repair(pid)
        assert _state(pid) == ([("FIG", 1)], (1, 1))
        assert (_rows_with_ids(other), _state(other)[1]) == before
    finally:
        _delete(pid)
        _delete(other)


def test_repair_is_rerunnable():
    pid = _insert("FIG/LEMON", 1, "solved", expected=5, answers=["fig"])
    pid2 = _insert("PEAR", 0, "partially solved", expected=1, answers=["PEAR"])
    try:
        _run_repair(pid, pid2)
        first = (_state(pid), _state(pid2))
        _run_repair(pid, pid2)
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


# One entry, one answer (user decision 2026-11-26): a '/' can be part of ONE
# answer, so the repair compares rows to the solution exactly and never
# re-splits the answers 065 kept whole. Built from their UTF-8 bytes so no
# backslash escaping can change them on the way here.
SPACEWALK = bytes.fromhex("282FE29795E383AEE29795292F").decode("utf-8")       # (/◕ヮ◕)/
BARRIER_TWO = bytes.fromhex("602F2F5C5C2F5C2F5C2F5C5C5C5C60").decode("utf-8")  # `//\\/\/\/\\\\`


def _rows_with_ids(pid):
    cur = mydb.cursor()
    cur.execute("SELECT id, answer, position FROM puzzle_answers WHERE puzzle_id = %s ORDER BY position",
                (pid,))
    rows = cur.fetchall()
    cur.close()
    mydb.commit()
    return rows


def _check_untouched(solution, answers, expected):
    pid = _insert(solution, 1, "solved", expected=expected, answers=answers)
    try:
        before = _rows_with_ids(pid)
        _run_repair(pid)
        assert _rows_with_ids(pid) == before
        assert [r[1] for r in before] == list(answers)
        assert _state(pid)[1] == (expected, 1)
    finally:
        _delete(pid)


def test_repair_keeps_spacewalk_whole():
    _check_untouched(SPACEWALK, [SPACEWALK], 1)


def test_repair_keeps_barrier_whole():
    _check_untouched(BARRIER_TWO, [BARRIER_TWO], 1)


def test_repair_still_splits_a_look_alike():
    # Only the exact listed bytes are whole answers; anything else still splits.
    _check([("(", 1), ("X)", 2)], 2, 1, solution="(/X)/", solved=1, status="solved")
    _check([("(", 1), ("X)", 2)], 2, 1, solution="(/X)/", solved=1, status="solved",
           answers=["WRONG"])


def test_repair_rebuilds_a_quirky_solution_to_the_same_texts():
    # Exact comparison re-selects 'A /B/' (spaces, trailing '/'): it is rebuilt
    # by 065's rules to the same answers, which is harmless before stage 3.
    _check([("A", 1), ("B", 2)], 2, 1, solution="A /B/", solved=1, status="solved",
           expected=2, answers=["A", "B"])


def test_repair_keeps_repeated_answers():
    _check_untouched("THIRTEEN/THIRTEEN", ["THIRTEEN", "THIRTEEN"], 2)


def test_repair_rejoins_a_wrongly_split_spacewalk():
    # Old 065 (or stage 1 code) may already have split a listed whole answer:
    # the drift selection must still pick it up, and the rebuild keeps it whole.
    _check([(SPACEWALK, 1)], 1, 1, solution=SPACEWALK, solved=1, status="solved",
           answers=["(", bytes.fromhex("E29795E383AEE29795").decode("utf-8") + ")"])


def test_repair_rejoins_a_wrongly_split_barrier():
    pieces = [p.strip() for p in BARRIER_TWO.split("/") if p.strip()]
    _check([(BARRIER_TWO, 1)], 1, 1, solution=BARRIER_TWO, solved=1, status="solved",
           answers=pieces)


def test_repair_keeps_a_spaced_join_of_slash_answers():
    # The derivation joins with ' / ' when any answer holds a '/'; 066 must agree.
    _check_untouched("FIG/APPLE / PEAR", ["FIG/APPLE", "PEAR"], 2)
