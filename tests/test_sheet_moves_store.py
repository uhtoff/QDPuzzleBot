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


def test_a_row_outlives_its_puzzle_with_no_puzzle_named(puzzles):
    """Migration 089 (was: the row went with the puzzle). A stub left by a move
    has to be removed even when its puzzle is deleted inside the hour, so the
    row stays, pending and due, with puzzle_id NULL."""
    hunt_id, pid, _ = puzzles
    move_id = SheetMovesDb.schedule(hunt_id, pid, "stub", "OLD", "500", T0, from_kind="own")
    try:
        _exec("DELETE FROM puzzles WHERE id = %s", (pid,))
        row = SheetMovesDb.get(move_id)
        assert row is not None
        assert (row["puzzle_id"], row["done_at"], row["cancelled_at"]) == (None, None, None)
        assert move_id in [r["id"] for r in SheetMovesDb.due(T0, limit=1000)]
    finally:
        _exec("DELETE FROM sheet_moves WHERE id = %s", (move_id,))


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


# --- migration 089: the old place's unfinished work ----------------------------

HOUR = datetime.timedelta(minutes=60)


def test_a_stub_with_old_tabs_is_due_at_once_and_one_without_only_at_its_hour(puzzles):
    hunt_id, pid, other = puzzles
    waiting = SheetMovesDb.schedule(hunt_id, pid, "stub", "OLD", "", T0 + HOUR, replace=False,
                                    from_kind="hunt", old_pages=["11", 12], clear_at=T0)
    clear = SheetMovesDb.schedule(hunt_id, other, "stub", "OLD", "500", T0 + HOUR,
                                  replace=False)
    assert _due_ids(T0 - MIN15, pid, other) == []
    assert _due_ids(T0, pid, other) == [waiting]
    assert _due_ids(T0 + HOUR, pid, other) == [waiting, clear]
    row = SheetMovesDb.get(waiting)
    assert (row["old_pages"], row["clear_at"], row["due_at"]) == (
        '["11", "12"]', T0, T0 + HOUR)
    due = next(r for r in SheetMovesDb.due(T0, limit=1000) if r["id"] == waiting)
    assert (due["old_pages"], due["clear_at"]) == ('["11", "12"]', T0)
    assert SheetMovesDb.pending_stubs(pid)[0]["old_pages"] == '["11", "12"]'
    assert [r["old_pages"] for r in SheetMovesDb.pending_stubs_in_hunt(hunt_id)
            if r["id"] == waiting] == ['["11", "12"]']
    assert SheetMovesDb.get(clear)["old_pages"] is None


def test_cleared_leaves_only_the_stub_to_remove_at_its_hour(puzzles):
    hunt_id, pid, _ = puzzles
    move_id = SheetMovesDb.schedule(hunt_id, pid, "stub", "OLD", "", T0 + HOUR, replace=False,
                                    old_pages=["11"], clear_at=T0)
    SheetMovesDb.retry_clear_at(move_id, T0 + MIN15)
    SheetMovesDb.cleared(move_id, 500)
    row = SheetMovesDb.get(move_id)
    assert (row["from_page_id"], row["old_pages"], row["clear_at"], row["attempts"],
            row["due_at"], row["done_at"]) == ("500", None, None, 0, T0 + HOUR, None)
    assert _due_ids(T0 + MIN15, pid) == []
    assert _due_ids(T0 + HOUR, pid) == [move_id]


def test_retry_clear_at_waits_and_counts_without_moving_the_hour(puzzles):
    hunt_id, pid, _ = puzzles
    move_id = SheetMovesDb.schedule(hunt_id, pid, "stub", "OLD", "", T0 + HOUR, replace=False,
                                    old_pages=["11"], clear_at=T0)
    SheetMovesDb.retry_clear_at(move_id, T0 + MIN15)
    row = SheetMovesDb.get(move_id)
    assert (row["clear_at"], row["attempts"], row["due_at"]) == (T0 + MIN15, 1, T0 + HOUR)
    assert _due_ids(T0, pid) == []
    assert _due_ids(T0 + MIN15, pid) == [move_id]


def test_bring_forward_makes_a_stub_due_now(puzzles):
    hunt_id, pid, _ = puzzles
    move_id = SheetMovesDb.schedule(hunt_id, pid, "stub", "OLD", "500", T0 + HOUR,
                                    replace=False)
    SheetMovesDb.bring_forward(move_id, T0)
    assert _due_ids(T0, pid) == [move_id]
    assert SheetMovesDb.get(move_id)["attempts"] == 0


def test_get_of_a_row_that_is_not_there():
    assert SheetMovesDb.get(0) is None


def test_overdue_in_hunt_lists_pending_rows_past_their_time(puzzles):
    hunt_id, pid, other = puzzles
    late = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", T0)
    clearing = SheetMovesDb.schedule(hunt_id, other, "stub", "F", "", T0 + 4 * MIN15,
                                     replace=False, old_pages=["9"], clear_at=T0)
    not_yet = SheetMovesDb.schedule(hunt_id, other, "stub", "G", "", T0 + 4 * MIN15,
                                    replace=False)
    done = SheetMovesDb.record_done(hunt_id, pid, "move", "A", "1", "own", "B", "2", T0)
    cancelled = SheetMovesDb.schedule(hunt_id, other, "solve", "LIVE", "222", T0)
    SheetMovesDb.mark_cancelled(cancelled, T0)

    ids = [r["id"] for r in SheetMovesDb.overdue_in_hunt(hunt_id, T0 + MIN15)
           if r["puzzle_id"] in (pid, other)]
    # The solve past its time, and the stub whose old tabs are past THEIR time
    # though its hour is not up. Not the one not yet due, nor done or cancelled.
    assert ids == [late, clearing]
    assert not_yet not in ids and done not in ids
    assert SheetMovesDb.overdue_in_hunt(hunt_id, T0 - MIN15) == [] or all(
        r["puzzle_id"] not in (pid, other) for r in SheetMovesDb.overdue_in_hunt(hunt_id, T0 - MIN15))


def test_a_deleted_puzzles_stub_is_due_at_once_but_not_a_retired_files(puzzles):
    """Hand-test 2026-12-25, check C11: the worker removes a deleted puzzle's
    note without waiting for its hour, so the row has to reach the worker."""
    hunt_id, pid, other = puzzles
    own = SheetMovesDb.schedule(hunt_id, pid, "stub", "OLDFILE", "500", T0 + HOUR,
                                replace=False, from_kind="own")
    retired = SheetMovesDb.schedule(hunt_id, other, "stub", "GROUPFILE", "600", T0 + HOUR,
                                    replace=False, from_kind="retired")
    try:
        assert [r["id"] for r in SheetMovesDb.due(T0, limit=1000) if r["id"] in (own, retired)] == []
        _exec("DELETE FROM puzzles WHERE id IN (%s, %s)", (pid, other))
        assert SheetMovesDb.get(own)["puzzle_id"] is None
        assert [r["id"] for r in SheetMovesDb.due(T0, limit=1000) if r["id"] in (own, retired)] == [own]
        # A failed try waits for its retry time, not the next tick.
        SheetMovesDb.retry_at(own, T0 + MIN15)
        assert [r["id"] for r in SheetMovesDb.due(T0, limit=1000) if r["id"] in (own, retired)] == []
        assert [r["id"] for r in SheetMovesDb.due(T0 + MIN15, limit=1000)
                if r["id"] in (own, retired)] == [own]
    finally:
        _exec("DELETE FROM sheet_moves WHERE id IN (%s, %s)", (own, retired))


def test_fingerprints_are_kept_with_the_old_tabs_and_can_be_saved_again(puzzles):
    from bot.core import sheet_moves
    hunt_id, pid, _ = puzzles
    move = SheetMovesDb.schedule(hunt_id, pid, "stub", "OLD", "", T0 + HOUR, replace=False,
                                 from_kind="hunt", clear_at=T0,
                                 old_pages=sheet_moves.page_entries({"11": "a", "12": "b"}))
    row = SheetMovesDb.get(move)
    assert sheet_moves.old_pages(row) == ["11", "12"]
    assert sheet_moves.old_prints(row) == {"11": "a", "12": "b"}
    SheetMovesDb.set_old_pages(move, sheet_moves.page_entries({"11": "a", "12": "c"}))
    assert sheet_moves.old_prints(SheetMovesDb.get(move)) == {"11": "a", "12": "c"}
