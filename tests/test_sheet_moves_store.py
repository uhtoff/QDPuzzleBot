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


# --- stage 3: where a tab left from, done records, stubs -----------------------

def _full(move_id):
    cur = mydb.cursor()
    cur.execute("SELECT hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, from_kind, "
                "to_sheet_id, to_page_id, done_at FROM sheet_moves WHERE id = %s", (move_id,))
    row = cur.fetchone()
    cur.close()
    return None if row is None else tuple(row)


def test_record_done_is_never_due(puzzles):
    hunt_id, pid, _ = puzzles
    SheetMovesDb.record_done(hunt_id, pid, "move", "OLD", "111", "own", "NEW", "222", T0)
    assert _due_ids(T0 + datetime.timedelta(days=1), pid) == []


def test_record_done_keeps_from_kind_and_addresses(puzzles):
    hunt_id, pid, _ = puzzles
    move_id = SheetMovesDb.record_done(hunt_id, pid, "move", "OLD", 111, "own", "NEW", 222, T0)
    assert _full(move_id) == (hunt_id, pid, "move", "OLD", "111", "own", "NEW", "222", T0)


def test_record_done_does_not_cancel_a_pending_move(puzzles):
    hunt_id, pid, _ = puzzles
    pending = SheetMovesDb.schedule(hunt_id, pid, "move", "A", "1", T0)
    SheetMovesDb.record_done(hunt_id, pid, "move", "OLD", "111", "", "NEW", "222", T0)
    assert _due_ids(T0, pid) == [pending]


def test_schedule_stores_from_kind(puzzles):
    hunt_id, pid, other = puzzles
    with_kind = SheetMovesDb.schedule(hunt_id, pid, "stub", "OLD", "", T0, from_kind="own")
    without = SheetMovesDb.schedule(hunt_id, other, "solve", "LIVE", "5", T0)
    assert _full(with_kind)[5] == "own"
    assert _full(without)[5] == ""
    row = next(r for r in SheetMovesDb.due(T0, limit=1000) if r["id"] == with_kind)
    assert row["from_kind"] == "own"


def test_schedule_can_keep_an_earlier_pending_row(puzzles):
    """A puzzle may have two stubs at once (two moves inside the hour)."""
    hunt_id, pid, _ = puzzles
    first = SheetMovesDb.schedule(hunt_id, pid, "stub", "A", "1", T0, replace=False)
    second = SheetMovesDb.schedule(hunt_id, pid, "stub", "B", "2", T0, replace=False)
    assert _due_ids(T0, pid) == [first, second]


def test_pending_stubs_lists_only_live_stub_rows(puzzles):
    hunt_id, pid, other = puzzles
    gone = SheetMovesDb.schedule(hunt_id, pid, "stub", "A", "1", T0, replace=False)
    SheetMovesDb.mark_cancelled(gone, T0)
    done = SheetMovesDb.schedule(hunt_id, pid, "stub", "C", "3", T0, replace=False)
    SheetMovesDb.mark_done(done, "", "", T0)
    live = SheetMovesDb.schedule(hunt_id, pid, "stub", "B", "2", T0, from_kind="own",
                                 replace=False)
    SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "9", T0)
    SheetMovesDb.schedule(hunt_id, other, "stub", "D", "4", T0, replace=False)
    rows = SheetMovesDb.pending_stubs(pid)
    assert [(r["id"], r["from_sheet_id"], r["from_page_id"], r["from_kind"]) for r in rows] == [
        (live, "B", "2", "own")]


def test_pending_stubs_newest_first(puzzles):
    hunt_id, pid, _ = puzzles
    first = SheetMovesDb.schedule(hunt_id, pid, "stub", "A", "1", T0, replace=False)
    second = SheetMovesDb.schedule(hunt_id, pid, "stub", "B", "2", T0, replace=False)
    assert [r["id"] for r in SheetMovesDb.pending_stubs(pid)] == [second, first]


def test_set_from_page_changes_only_that_row(puzzles):
    hunt_id, pid, _ = puzzles
    first = SheetMovesDb.schedule(hunt_id, pid, "stub", "A", "", T0, replace=False)
    second = SheetMovesDb.schedule(hunt_id, pid, "stub", "B", "", T0, replace=False)
    SheetMovesDb.set_from_page(first, 77)
    assert _full(first)[4] == "77"
    assert _full(second)[4] == ""


def test_pending_stubs_in_hunt_lists_every_standing_stub(puzzles):
    hunt_id, pid, other = puzzles
    a = SheetMovesDb.schedule(hunt_id, pid, "stub", "A", "1", T0, from_kind="own", replace=False)
    b = SheetMovesDb.schedule(hunt_id, other, "stub", "B", "2", T0, replace=False)
    gone = SheetMovesDb.schedule(hunt_id, other, "stub", "C", "3", T0, replace=False)
    SheetMovesDb.mark_done(gone, "", "", T0)
    SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "9", T0)
    mine = [(r["id"], r["from_sheet_id"], r["from_page_id"], r["from_kind"])
            for r in SheetMovesDb.pending_stubs_in_hunt(hunt_id) if r["puzzle_id"] in (pid, other)]
    assert mine == [(a, "A", "1", "own"), (b, "B", "2", "")]
