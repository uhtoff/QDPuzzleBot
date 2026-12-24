"""sheet_moves storage against the real schema (LIVE puzzlebot_test; needs
migration 086). Raw inserts, torn down in finally, as
tests/test_activity_slots_live_db.py."""
import datetime

import pytest

from bot.store import SheetMovesDb, mydb
from tests.conftest import live_hunt_id

T0 = datetime.datetime(2026, 12, 24, 14, 0)
MIN15 = datetime.timedelta(minutes=15)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _row(move_id):
    cur = mydb.cursor()
    cur.execute("SELECT due_at, attempts, done_at, cancelled_at, to_sheet_id, to_page_id "
                "FROM sheet_moves WHERE id = %s", (move_id,))
    row = cur.fetchone()
    cur.close()
    return None if row is None else tuple(row)


@pytest.fixture
def puzzles():
    """Two real puzzles under a real hunt; they and their moves are removed after."""
    hunt_id = live_hunt_id()
    ids = [_exec("INSERT INTO puzzles (name, hunt_id) VALUES (%s, %s)",
                 (f"sheet moves live {n}", hunt_id)) for n in ("a", "b")]
    try:
        yield hunt_id, ids[0], ids[1]
    finally:
        for pid in ids:
            _exec("DELETE FROM sheet_moves WHERE puzzle_id = %s", (pid,))
            _exec("DELETE FROM puzzles WHERE id = %s", (pid,))


def _due_ids(now, *puzzle_ids):
    return [r["id"] for r in SheetMovesDb.due(now, limit=1000) if r["puzzle_id"] in puzzle_ids]


def test_schedule_then_due_returns_it_only_once_due(puzzles):
    hunt_id, pid, _ = puzzles
    move_id = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", T0 + MIN15)
    assert _due_ids(T0 + datetime.timedelta(minutes=14), pid) == []
    assert _due_ids(T0 + MIN15, pid) == [move_id]
    row = next(r for r in SheetMovesDb.due(T0 + MIN15, limit=1000) if r["id"] == move_id)
    assert (row["hunt_id"], row["puzzle_id"], row["kind"], row["from_sheet_id"],
            row["from_page_id"], row["due_at"], row["attempts"]) == (
        hunt_id, pid, "solve", "LIVE", "111", T0 + MIN15, 0)


def test_second_schedule_replaces_the_first(puzzles):
    hunt_id, pid, _ = puzzles
    first = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", T0 + MIN15)
    second = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111",
                                   T0 + datetime.timedelta(minutes=20))
    assert first != second
    assert _due_ids(T0 + datetime.timedelta(hours=1), pid) == [second]
    assert _row(first)[3] is not None            # the first is cancelled


def test_cancel_pending_leaves_other_puzzles_alone(puzzles):
    hunt_id, pid_a, pid_b = puzzles
    SheetMovesDb.schedule(hunt_id, pid_a, "solve", "LIVE", "111", T0)
    kept = SheetMovesDb.schedule(hunt_id, pid_b, "solve", "LIVE", "222", T0)
    assert SheetMovesDb.cancel_pending(pid_a, "solve", T0) == 1
    assert SheetMovesDb.cancel_pending(pid_a, "solve", T0) == 0      # nothing left
    assert _due_ids(T0, pid_a, pid_b) == [kept]


def test_cancel_pending_leaves_other_kinds_alone(puzzles):
    hunt_id, pid, _ = puzzles
    other = SheetMovesDb.schedule(hunt_id, pid, "stub", "LIVE", "111", T0)
    assert SheetMovesDb.cancel_pending(pid, "solve", T0) == 0
    assert _due_ids(T0, pid) == [other]


def test_done_and_cancelled_rows_are_never_due(puzzles):
    hunt_id, pid_a, pid_b = puzzles
    done = SheetMovesDb.schedule(hunt_id, pid_a, "solve", "LIVE", "111", T0)
    gone = SheetMovesDb.schedule(hunt_id, pid_b, "solve", "LIVE", "222", T0)
    SheetMovesDb.mark_done(done, "SOLVED", "999", T0 + MIN15)
    SheetMovesDb.mark_cancelled(gone, T0 + MIN15)
    assert _due_ids(T0 + datetime.timedelta(days=1), pid_a, pid_b) == []
    assert _row(done) == (T0, 0, T0 + MIN15, None, "SOLVED", "999")
    assert _row(gone) == (T0, 0, None, T0 + MIN15, "", "")


def test_retry_at_pushes_due_at_and_counts_the_attempt(puzzles):
    hunt_id, pid, _ = puzzles
    move_id = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", T0)
    SheetMovesDb.retry_at(move_id, T0 + datetime.timedelta(minutes=5))
    assert _due_ids(T0, pid) == []
    row = next(r for r in SheetMovesDb.due(T0 + MIN15, limit=1000) if r["id"] == move_id)
    assert (row["due_at"], row["attempts"]) == (T0 + datetime.timedelta(minutes=5), 1)


def test_due_is_oldest_first(puzzles):
    hunt_id, pid_a, pid_b = puzzles
    later = SheetMovesDb.schedule(hunt_id, pid_a, "solve", "LIVE", "111", T0 + MIN15)
    sooner = SheetMovesDb.schedule(hunt_id, pid_b, "solve", "LIVE", "222", T0)
    assert _due_ids(T0 + MIN15, pid_a, pid_b) == [sooner, later]


def test_a_timezone_aware_time_is_stored_as_utc(puzzles):
    hunt_id, pid, _ = puzzles
    aware = (T0 + MIN15).replace(tzinfo=datetime.timezone.utc)
    move_id = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", aware)
    assert _due_ids(aware - datetime.timedelta(minutes=1), pid) == []
    assert _due_ids(aware, pid) == [move_id]
    assert _row(move_id)[0] == T0 + MIN15


def test_deleting_the_puzzle_deletes_its_rows(puzzles):
    hunt_id, pid, _ = puzzles
    move_id = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", T0)
    _exec("DELETE FROM puzzles WHERE id = %s", (pid,))
    assert _row(move_id) is None
