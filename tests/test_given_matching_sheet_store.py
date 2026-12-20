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


def test_a_matching_tab_read_from_the_database_is_seen_by_the_sheet_codes_placement_rules():
    """The fault seen on test 2026-12-20: a new mini's tab was made BEFORE its
    parent's matching tab, because the flag came back from MySQL as the int 1 and
    the placement code asked `is True`. The flags are bools wherever a row
    becomes a sheet; this goes from the real store to the real rule."""
    import asyncio
    from unittest.mock import AsyncMock
    from bot.cogs.puzzles_gsheet import GoogleSheets

    pid = _insert_puzzle()
    try:
        _add_sheet(pid, "Scratch")
        matching = _add_sheet(pid, "Matching", flag=True)
        parent = PuzzleJsonDb.get_by_attr(id=pid)
        parent.google_page_id = "500"
        flags = {s.puzzle_name: (s.given_matching, s.solver_tab, s.on_solved_sheet)
                 for s in parent.additional_sheets}
        assert flags == {"Scratch": (False, False, False), "Matching": (True, False, False)}
        assert all(type(v) is bool for vs in flags.values() for v in vs)
        assert SheetsJsonDb.get_given_matching(pid).given_matching is True

        cog = GoogleSheets.__new__(GoogleSheets)
        cog.spreadsheet_of = lambda o: "LIVE"

        def sheet(page, index):
            return {"properties": {"sheetId": page, "title": str(page), "index": index}}
        cog.sheet_list = AsyncMock(return_value={"sheets": [
            sheet("500", 3), sheet(matching.google_page_id, 4), sheet("900", 5)]})
        # After the parent's tab AND its matching tab: 5, not 4.
        assert asyncio.run(cog.mini_insert_index(parent, [])) == 5
        assert cog._matching_pages(parent, "LIVE") == {matching.google_page_id}
    finally:
        _delete_puzzle(pid)
