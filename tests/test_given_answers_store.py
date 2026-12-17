"""Given answers, stage 1, task 1: puzzle_answers.given (migration 081) splits what a
puzzle holds into its own answers (`answers`) and the ones it hands out
(`given_answers`). A given row must never be read as, or written over by, an own answer.

LIVE MySQL (puzzlebot_test), following tests/test_puzzle_answers_store.py: each test
inserts its own puzzles and deletes them in a finally block (rows cascade).
"""

from bot.store import PuzzleJsonDb, mydb
from tests.conftest import live_hunt_id


def _insert_puzzle(name="GivenTest"):
    cur = mydb.cursor()
    cur.execute("INSERT INTO puzzles (hunt_id, name) VALUES (%s, %s)", (live_hunt_id(), name))
    pid = cur.lastrowid
    cur.close()
    mydb.commit()
    return pid


def _insert_answer(puzzle_id, answer, position, given=0):
    cur = mydb.cursor()
    cur.execute(
        "INSERT INTO puzzle_answers (puzzle_id, answer, position, `given`)"
        " VALUES (%s, %s, %s, %s)",
        (puzzle_id, answer, position, given),
    )
    rid = cur.lastrowid
    cur.close()
    mydb.commit()
    return rid


def _delete_puzzle(puzzle_id):
    cur = mydb.cursor()
    cur.execute("DELETE FROM puzzles WHERE id = %s", (puzzle_id,))
    cur.close()
    mydb.commit()


def _rows(puzzle_id, given):
    cur = mydb.cursor(dictionary=True)
    cur.execute(
        "SELECT answer FROM puzzle_answers WHERE puzzle_id = %s AND `given` = %s"
        " ORDER BY position, id", (puzzle_id, given))
    rows = [r["answer"] for r in cur.fetchall()]
    cur.close()
    return rows


def _seed(pid):
    """own: PLUM(1), PEAR(2); given: ARIEL(1), BAKER(2)."""
    _insert_answer(pid, "PLUM", 1)
    _insert_answer(pid, "PEAR", 2)
    _insert_answer(pid, "ARIEL", 1, given=1)
    _insert_answer(pid, "BAKER", 2, given=1)


def test_hydrate_splits_given_from_own():
    pid = _insert_puzzle()
    try:
        _seed(pid)
        p = PuzzleJsonDb.get_by_attr(id=pid)
        assert [a.answer for a in p.answers] == ["PLUM", "PEAR"]
        assert [a.answer for a in p.given_answers] == ["ARIEL", "BAKER"]
    finally:
        _delete_puzzle(pid)


def test_puzzle_with_no_given_rows_loads_an_empty_list():
    pid = _insert_puzzle()
    try:
        _insert_answer(pid, "PLUM", 1)
        assert PuzzleJsonDb.get_by_attr(id=pid).given_answers == []
    finally:
        _delete_puzzle(pid)


def test_dirty_commit_dropping_one_own_answer_keeps_given():
    pid = _insert_puzzle()
    try:
        _seed(pid)
        p = PuzzleJsonDb.get_by_attr(id=pid)
        p.answers = [p.answers[0]]
        p.answers_dirty = True
        PuzzleJsonDb.commit(p)
        assert _rows(pid, given=0) == ["PLUM"]
        assert _rows(pid, given=1) == ["ARIEL", "BAKER"]
    finally:
        _delete_puzzle(pid)


def test_dirty_commit_clearing_every_own_answer_keeps_given():  # the !unsolve path
    pid = _insert_puzzle()
    try:
        _seed(pid)
        p = PuzzleJsonDb.get_by_attr(id=pid)
        p.answers = []
        p.answers_dirty = True
        PuzzleJsonDb.commit(p)
        assert _rows(pid, given=0) == []
        assert _rows(pid, given=1) == ["ARIEL", "BAKER"]
    finally:
        _delete_puzzle(pid)


def test_dirty_commit_does_not_touch_a_given_row_through_a_stale_own_id():
    """An UPDATE for an own answer's id must not rewrite a given row, even if that id
    belongs to one (a stale object)."""
    pid = _insert_puzzle()
    try:
        _seed(pid)
        p = PuzzleJsonDb.get_by_attr(id=pid)
        p.answers[0].id = p.given_answers[0].id  # points the own answer at ARIEL's row
        p.answers[0].answer = "CLOBBER"
        p.answers_dirty = True
        PuzzleJsonDb.commit(p)
        assert _rows(pid, given=1) == ["ARIEL", "BAKER"]
    finally:
        _delete_puzzle(pid)


def test_add_given_continues_positions_and_marks_rows():
    pid = _insert_puzzle()
    try:
        PuzzleJsonDb.add_given_answers(pid, ["ARIEL", "BAKER"], "sam")
        added = PuzzleJsonDb.add_given_answers(pid, ["CAROL"], "sam")
        assert [(a.answer, a.position) for a in added] == [("CAROL", 3)]
        assert added[0].id > 0 and added[0].created_by == "sam"
        assert [a.answer for a in PuzzleJsonDb.get_given_answers(pid)] == [
            "ARIEL", "BAKER", "CAROL"]
        assert _rows(pid, given=1) == ["ARIEL", "BAKER", "CAROL"]
        assert _rows(pid, given=0) == []
    finally:
        _delete_puzzle(pid)


def test_add_given_numbers_from_given_positions_not_own():
    pid = _insert_puzzle()
    try:
        _insert_answer(pid, "PLUM", 7)
        added = PuzzleJsonDb.add_given_answers(pid, ["ARIEL"], None)
        assert [a.position for a in added] == [1]
    finally:
        _delete_puzzle(pid)


def test_update_and_delete_given_refuse_an_own_answer():
    pid = _insert_puzzle()
    try:
        own_id = _insert_answer(pid, "PLUM", 1)
        given_id = _insert_answer(pid, "ARIEL", 1, given=1)
        assert PuzzleJsonDb.update_given_answer(pid, own_id, "X") is False
        assert PuzzleJsonDb.delete_given_answer(pid, own_id) is False
        assert _rows(pid, given=0) == ["PLUM"]
        assert PuzzleJsonDb.update_given_answer(pid, given_id, "ARIEL B") is True
        assert _rows(pid, given=1) == ["ARIEL B"]
        assert PuzzleJsonDb.delete_given_answer(pid, given_id) is True
        assert _rows(pid, given=1) == []
    finally:
        _delete_puzzle(pid)


def test_update_and_delete_given_refuse_another_puzzles_row():
    pid = _insert_puzzle()
    other = _insert_puzzle("GivenOther")
    try:
        given_id = _insert_answer(pid, "ARIEL", 1, given=1)
        assert PuzzleJsonDb.update_given_answer(other, given_id, "X") is False
        assert PuzzleJsonDb.delete_given_answer(other, given_id) is False
        assert _rows(pid, given=1) == ["ARIEL"]
    finally:
        _delete_puzzle(pid)
        _delete_puzzle(other)


def test_deleting_the_puzzle_deletes_its_given_rows():
    pid = _insert_puzzle()
    try:
        _seed(pid)
    finally:
        _delete_puzzle(pid)
    assert _rows(pid, given=1) == []
