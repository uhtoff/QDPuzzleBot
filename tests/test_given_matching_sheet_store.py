"""Given answers, stage 3, task 1: additional_sheets.given_matching (migration 082)
marks a puzzle's bot-owned matching tab; SheetsJsonDb.get_given_matching finds it.

LIVE MySQL (puzzlebot_test), following tests/test_given_answers_store.py: each test
inserts its own puzzles and deletes them in a finally block (sheet rows cascade).
"""

from bot.store import AdditionalSheetData, PuzzleJsonDb, SheetsJsonDb, mydb
from tests.conftest import live_hunt_id


def _insert_puzzle(name="MatchingTest"):
    cur = mydb.cursor()
    cur.execute("INSERT INTO puzzles (hunt_id, name) VALUES (%s, %s)", (live_hunt_id(), name))
    pid = cur.lastrowid
    cur.close()
    mydb.commit()
    return pid


def _delete_puzzle(puzzle_id):
    cur = mydb.cursor()
    cur.execute("DELETE FROM puzzles WHERE id = %s", (puzzle_id,))
    cur.close()
    mydb.commit()


def _add_sheet(puzzle_id, name, flag=False):
    sheet = AdditionalSheetData(
        puzzle_id=puzzle_id, hunt_id=live_hunt_id(), puzzle_name=name,
        google_page_id=f"gid-{puzzle_id}-{name}", given_matching=flag)
    SheetsJsonDb.commit(sheet)
    return sheet


def _count_sheets(puzzle_id):
    cur = mydb.cursor()
    cur.execute("SELECT COUNT(*) FROM additional_sheets WHERE puzzle_id = %s", (puzzle_id,))
    n = cur.fetchone()[0]
    cur.close()
    mydb.commit()
    return n


def test_flag_round_trips_through_commit_and_hydrate():
    pid = _insert_puzzle()
    try:
        _add_sheet(pid, "Scratch")
        _add_sheet(pid, "Matching", flag=True)
        p = PuzzleJsonDb.get_by_attr(id=pid)
        assert [(s.puzzle_name, s.given_matching) for s in p.additional_sheets] == [
            ("Scratch", False), ("Matching", True)]
    finally:
        _delete_puzzle(pid)


def test_get_given_matching_finds_only_the_flagged_one_of_this_puzzle():
    pid = _insert_puzzle("MatchingA")
    other = _insert_puzzle("MatchingB")
    try:
        _add_sheet(pid, "Scratch")
        _add_sheet(pid, "Matching", flag=True)
        _add_sheet(other, "Scratch")
        found = SheetsJsonDb.get_given_matching(pid)
        assert found.puzzle_name == "Matching"
        assert found.given_matching is True or found.given_matching == 1
        assert found.puzzle_id == pid
        assert SheetsJsonDb.get_given_matching(other) is None
    finally:
        _delete_puzzle(pid)
        _delete_puzzle(other)


def test_deleting_the_puzzle_deletes_the_row():
    pid = _insert_puzzle()
    try:
        _add_sheet(pid, "Matching", flag=True)
        assert _count_sheets(pid) == 1
    finally:
        _delete_puzzle(pid)
    assert _count_sheets(pid) == 0
    assert SheetsJsonDb.get_given_matching(pid) is None
