"""find_moved_sheet against the real schema (LIVE puzzlebot_test; migration 088).

An address nothing lives at any more is answered with where its tab went
(sheet engine stage 3): the puzzle's CURRENT place, read fresh, so there are no
chains to follow however many times it has moved."""
import asyncio
import datetime

import pytest

from bot.store import SheetMovesDb, mydb
from bot.web import data

GUILD_SNOW = 990000000000000088
T0 = datetime.datetime(2026, 12, 24, 14, 0)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _find(sheet, gid):
    return asyncio.run(data.find_moved_sheet(sheet, gid))


def _url(sheet, page):
    return f"https://docs.google.com/spreadsheets/d/{sheet}/edit#gid={page}"


@pytest.fixture
def world():
    """A hunt whose own spreadsheet is M3HUNT (solved one M3SOLVED), with Hall
    (and its subpuzzle Left) and Kid. Each test sets where they are now."""
    guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)", (GUILD_SNOW, "m3"))
    try:
        hunt = _exec("INSERT INTO hunts (name, guild_id, archived, google_sheet_id, "
                     "solved_sheet_id) VALUES (%s,%s,0,%s,%s)", ("m3 hunt", guild, "M3HUNT", "M3SOLVED"))
        ids = {name: _exec("INSERT INTO puzzles (name, hunt_id) VALUES (%s,%s)", (name, hunt))
               for name in ("Hall", "Left", "Kid")}
        hidden = _exec("INSERT INTO tag_group (hunt_id, target_puzzle_id, type) "
                       "VALUES (%s,%s,'Minimeta')", (hunt, ids["Hall"]))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s,%s,'subpuzzle')",
              (hidden, ids["Left"]))
        yield {"hunt": hunt, **ids}
    finally:
        _exec("DELETE FROM guilds WHERE id = %s", (guild,))


def _now_at(puzzle_id, sheet, page, on_solved=0):
    _exec("UPDATE puzzles SET google_sheet_id=%s, google_page_id=%s, on_solved_sheet=%s "
          "WHERE id=%s", (sheet, page, on_solved, puzzle_id))


def _moved(w, name, from_sheet, from_page, from_kind, at=T0, kind="move"):
    return SheetMovesDb.record_done(w["hunt"], w[name], kind, from_sheet, from_page,
                                    from_kind, "x", "x", at)


def test_old_own_file_is_matched_on_the_spreadsheet_alone(world):
    w = world
    _now_at(w["Hall"], "", "1011")
    _now_at(w["Left"], "", "1021")
    _moved(w, "Hall", "M3OWN", "11", "own")
    _moved(w, "Left", "M3OWN", "21", "own")
    for gid in (None, 11, 4242):            # no tab, Hall's old tab, a tab nobody recorded
        found = _find("M3OWN", gid)
        assert found["puzzle"]["id"] == w["Hall"]
        assert found["moved_to"] == _url("M3HUNT", "1011")
    # The subpuzzle's old tab goes to the subpuzzle's new tab; its chat is its parent's.
    found = _find("M3OWN", 21)
    assert found["puzzle"]["id"] == w["Hall"]
    assert found["moved_to"] == _url("M3HUNT", "1021")


def test_old_tab_in_a_shared_file_needs_its_gid(world):
    w = world
    _now_at(w["Hall"], "M3NEWFILE", "1011")
    _moved(w, "Hall", "M3HUNT", "11", "hunt")
    assert _find("M3HUNT", 11)["moved_to"] == _url("M3NEWFILE", "1011")
    assert _find("M3HUNT", 12) is None
    assert _find("M3HUNT", None) is None
    assert _find("M3ELSEWHERE", 11) is None


def test_a_retired_groups_file_is_matched_on_its_tabs_never_on_the_file_alone(world):
    """Two puzzles left a group's file, which was then retired (its rows
    re-kinded, review 2026-12-25). Each old tab still finds its own puzzle; a
    tab nobody recorded (a note, the group's notes tab, one added by hand)
    finds NOTHING. Re-kinded "own" it found whichever puzzle left last, and a
    browser tab sitting on a note was sent to that puzzle's sheet."""
    w = world
    _now_at(w["Hall"], "M3HALLFILE", "1011")
    _now_at(w["Kid"], "M3KIDFILE", "1031")
    _moved(w, "Hall", "M3GROUP", "11", "group")
    _moved(w, "Kid", "M3GROUP", "31", "group", at=T0 + datetime.timedelta(minutes=5))
    assert SheetMovesDb.rekind_from(w["hunt"], "M3GROUP", "group", "retired") == 2
    assert _find("M3GROUP", 11)["moved_to"] == _url("M3HALLFILE", "1011")
    assert _find("M3GROUP", 31)["moved_to"] == _url("M3KIDFILE", "1031")
    assert _find("M3GROUP", 600) is None
    assert _find("M3GROUP", None) is None


def test_moved_lookup_answers_current_place_after_several_moves(world):
    w = world
    hour = datetime.timedelta(hours=1)
    _moved(w, "Hall", "M3OWN", "11", "own", T0)                 # own -> hunt
    _moved(w, "Hall", "M3HUNT", "1011", "hunt", T0 + hour)      # hunt -> a new file
    _moved(w, "Hall", "M3SECOND", "2011", "own", T0 + 2 * hour)  # -> hunt again
    _now_at(w["Hall"], "", "3011")
    for sheet, gid in (("M3OWN", 11), ("M3HUNT", 1011), ("M3SECOND", None)):
        assert _find(sheet, gid)["moved_to"] == _url("M3HUNT", "3011")


def test_an_address_the_puzzle_is_at_again_is_not_a_moved_answer(world):
    """Undo: it left M3OWN and came back. The ordinary lookup answers that."""
    w = world
    _moved(w, "Hall", "M3OWN", "11", "own")
    _now_at(w["Hall"], "M3OWN", "5011")
    assert _find("M3OWN", 11) is None
    assert _find("M3OWN", None) is None


def test_pending_cancelled_and_stub_rows_are_not_addresses(world):
    w = world
    _now_at(w["Kid"], "M3NEWFILE", "1")
    pending = SheetMovesDb.schedule(w["hunt"], w["Kid"], "solve", "M3HUNT", "31", T0)
    assert _find("M3HUNT", 31) is None
    SheetMovesDb.mark_cancelled(pending, T0)
    assert _find("M3HUNT", 31) is None
    stub = SheetMovesDb.schedule(w["hunt"], w["Kid"], "stub", "M3HUNT", "32", T0, replace=False)
    SheetMovesDb.mark_done(stub, "", "", T0)
    assert _find("M3HUNT", 32) is None


def test_a_solve_moved_tab_is_answered(world):
    """A stage 0 row: scheduled, then closed by the worker; from_kind ''."""
    w = world
    row = SheetMovesDb.schedule(w["hunt"], w["Kid"], "solve", "M3HUNT", "31", T0)
    SheetMovesDb.mark_done(row, "M3SOLVED", "931", T0)
    _now_at(w["Kid"], "", "931", on_solved=1)
    assert _find("M3HUNT", 31)["moved_to"] == _url("M3SOLVED", "931")


def test_an_unsolve_moved_tab_is_answered(world):
    w = world
    _moved(w, "Kid", "M3SOLVED", "931", "", kind="unsolve")
    _now_at(w["Kid"], "", "32")
    assert _find("M3SOLVED", 931)["moved_to"] == _url("M3HUNT", "32")


def test_a_puzzle_with_no_sheet_now_is_no_answer(world):
    w = world
    _moved(w, "Kid", "M3HUNT", "31", "hunt")
    _now_at(w["Kid"], "", "")
    assert _find("M3HUNT", 31) is None


def test_no_spreadsheet_is_no_answer(world):
    assert _find("", 5) is None


def test_a_deleted_puzzles_rows_do_not_hide_a_living_puzzles(world):
    """Rows outlive their puzzle since migration 089 (puzzle_id NULL). Kid's is
    the newer move from this file, and would win the match if it counted."""
    w = world
    _now_at(w["Hall"], "", "1011")
    _moved(w, "Hall", "M3OWN", "11", "own", at=T0)
    _moved(w, "Kid", "M3OWN", "31", "own", at=T0 + datetime.timedelta(minutes=5))
    _exec("DELETE FROM puzzles WHERE id = %s", (w["Kid"],))
    found = _find("M3OWN", None)
    assert found["puzzle"]["id"] == w["Hall"]
    assert found["moved_to"] == _url("M3HUNT", "1011")
