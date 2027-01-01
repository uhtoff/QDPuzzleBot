"""A group's file in the store (LIVE puzzlebot_test; needs migration 090).
Each test makes its own hunt, groups and puzzles and removes them in a finally,
as tests/test_sheet_files_store.py.

Sheet engine stage 4: a group names its file (tag_group.google_sheet_id), the
file's sheet_files row is kind 'group', and a puzzle whose spreadsheet is one
reads shared_file."""
import datetime

import pytest

from bot.store import (PuzzleJsonDb, SheetFilesDb, SheetMovesDb, TagGroupJsonDb, mydb)

GUILD_SNOWFLAKE = 990000000000000090
T0 = datetime.datetime(2026, 12, 25, 10, 0)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _one(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    row = cur.fetchone()
    cur.close()
    return None if row is None else tuple(row)


class _World:
    def __init__(self):
        self.guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)",
                           (GUILD_SNOWFLAKE, "group files live test"))
        self.hunts = []
        self.groups = []

    def hunt(self):
        h = _exec("INSERT INTO hunts (name, guild_id, archived, google_sheet_id) "
                  "VALUES (%s, %s, 0, %s)",
                  (f"group files {len(self.hunts)}", self.guild, f"HUNT90-{len(self.hunts)}"))
        self.hunts.append(h)
        return h

    def puzzle(self, hunt_id, name, sheet=""):
        return _exec("INSERT INTO puzzles (name, hunt_id, google_sheet_id) VALUES (%s, %s, %s)",
                     (name, hunt_id, sheet))

    def group(self, hunt_id, name, target=0):
        g = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, "
                  "status) VALUES (%s, %s, %s, 'Metapuzzle', NULL, 'active')",
                  (name, hunt_id, target))
        self.groups.append(g)
        return g

    def close(self):
        for g in self.groups:
            _exec("DELETE FROM tag_group WHERE id = %s", (g,))
        for h in self.hunts:
            _exec("DELETE FROM sheet_moves WHERE hunt_id = %s", (h,))
            _exec("DELETE FROM puzzles WHERE hunt_id = %s", (h,))
            _exec("DELETE FROM hunts WHERE id = %s", (h,))
        _exec("DELETE FROM guilds WHERE id = %s", (self.guild,))


@pytest.fixture
def world():
    w = _World()
    try:
        yield w
    finally:
        w.close()


def test_set_file_is_read_back_and_a_whole_commit_does_not_clear_it(world):
    h = world.hunt()
    g = world.group(h, "Plum")
    stale = TagGroupJsonDb.get_by_attr(id=g)
    assert stale.google_sheet_id == ""

    TagGroupJsonDb.set_file(g, "FILE90")
    assert TagGroupJsonDb.get_by_attr(id=g).google_sheet_id == "FILE90"

    # A copy read before the file was set, saved whole: the file stays.
    stale.name = "Plum renamed"
    TagGroupJsonDb.commit(stale)
    fresh = TagGroupJsonDb.get_by_attr(id=g)
    assert (fresh.name, fresh.google_sheet_id) == ("Plum renamed", "FILE90")

    TagGroupJsonDb.set_file(g, "")
    assert TagGroupJsonDb.get_by_attr(id=g).google_sheet_id == ""


def test_groups_of_file_lists_every_group_naming_it_oldest_first(world):
    h, other = world.hunt(), world.hunt()
    first, second, elsewhere = (world.group(h, "A"), world.group(h, "B"), world.group(h, "C"))
    foreign = world.group(other, "D")
    for g in (second, first, foreign):
        TagGroupJsonDb.set_file(g, "SHARED90")
    TagGroupJsonDb.set_file(elsewhere, "OTHER90")

    assert [g.id for g in TagGroupJsonDb.groups_of_file(h, "SHARED90")] == [first, second]
    assert TagGroupJsonDb.groups_of_file(h, "") == []


def test_make_group_turns_an_own_row_into_a_group_row(world):
    h = world.hunt()
    world.puzzle(h, "target", "OWN90")
    SheetFilesDb.sync_hunt(h)
    assert SheetFilesDb.kind_of(h, "OWN90") == "own"

    SheetFilesDb.make_group(h, "OWN90", 41, True)

    row = SheetFilesDb.row_of(h, "OWN90")
    assert (row["kind"], row["forming_group_id"], row["in_solved_folder"]) == ("group", 41, 1)
    # The sync leaves a group's row alone, and does not add an 'own' one beside it.
    assert SheetFilesDb.sync_hunt(h) == (0, 0)
    assert SheetFilesDb.kind_of(h, "OWN90") == "group"


def test_make_group_on_a_group_row_keeps_who_formed_it(world):
    h = world.hunt()
    SheetFilesDb.make_group(h, "G90", 41, False)
    SheetFilesDb.make_group(h, "G90", 99, True)

    row = SheetFilesDb.row_of(h, "G90")
    assert (row["forming_group_id"], row["in_solved_folder"]) == (41, 0)


def test_setters_and_drop_touch_only_that_group_file(world):
    h = world.hunt()
    SheetFilesDb.make_group(h, "G90A", 1, False)
    SheetFilesDb.make_group(h, "G90B", 2, False)

    SheetFilesDb.set_in_solved_folder(h, "G90A", True)
    SheetFilesDb.set_forming_group(h, "G90A", 7)
    assert [(r["spreadsheet_id"], r["forming_group_id"], r["in_solved_folder"])
            for r in SheetFilesDb.group_files(h)] == [("G90A", 7, 1), ("G90B", 2, 0)]

    SheetFilesDb.drop_group(h, "G90A")
    assert SheetFilesDb.row_of(h, "G90A") is None
    assert SheetFilesDb.kind_of(h, "G90B") == "group"
    # The hunt's own row is not a group's: drop_group leaves it.
    SheetFilesDb.sync_hunt(h)
    SheetFilesDb.drop_group(h, "HUNT90-0")
    assert SheetFilesDb.kind_of(h, "HUNT90-0") == "hunt"


def test_mark_edited_is_for_group_files_only_and_never_goes_back(world):
    h = world.hunt()
    world.puzzle(h, "own", "OWN90E")
    SheetFilesDb.sync_hunt(h)
    SheetFilesDb.make_group(h, "G90E", 1, False)

    assert SheetFilesDb.mark_edited("OWN90E", T0) is False
    assert SheetFilesDb.mark_edited("NOWHERE90", T0) is False
    assert SheetFilesDb.mark_edited("G90E", T0) is True
    assert SheetFilesDb.row_of(h, "G90E")["last_edit_at"] == T0

    earlier = T0 - datetime.timedelta(minutes=5)
    assert SheetFilesDb.mark_edited("G90E", earlier) is True
    assert SheetFilesDb.row_of(h, "G90E")["last_edit_at"] == T0
    later = T0.replace(tzinfo=datetime.timezone.utc) + datetime.timedelta(minutes=5)
    SheetFilesDb.mark_edited("G90E", later)
    assert SheetFilesDb.row_of(h, "G90E")["last_edit_at"] == T0 + datetime.timedelta(minutes=5)


def test_shared_file_is_read_for_puzzles_in_a_group_file_only(world):
    h, other = world.hunt(), world.hunt()
    in_group = world.puzzle(h, "in group", "G90S")
    own = world.puzzle(h, "own", "OWN90S")
    tab = world.puzzle(h, "tab")
    # The same spreadsheet id recorded in another hunt, where it is not a group's.
    foreign = world.puzzle(other, "foreign", "G90S")
    SheetFilesDb.make_group(h, "G90S", 1, False)

    by_id = {p.id: p for p in PuzzleJsonDb.get_all_from_hunt(h)}
    assert (by_id[in_group].shared_file, by_id[own].shared_file, by_id[tab].shared_file) == (
        True, False, False)
    assert PuzzleJsonDb.get_by_attr(id=in_group).shared_file is True
    assert PuzzleJsonDb.get_by_attr(id=foreign).shared_file is False


def test_sheet_moved_once_is_set_cleared_and_survives_a_whole_commit(world):
    h = world.hunt()
    pid = world.puzzle(h, "mover")
    stale = PuzzleJsonDb.get_by_attr(id=pid)
    assert stale.sheet_moved_once is False

    PuzzleJsonDb.mark_sheet_moved_once(pid)
    assert PuzzleJsonDb.get_by_attr(id=pid).sheet_moved_once is True

    stale.status = "in progress"
    PuzzleJsonDb.commit(stale)
    assert PuzzleJsonDb.get_by_attr(id=pid).sheet_moved_once is True

    PuzzleJsonDb.mark_sheet_moved_once(pid, False)
    assert PuzzleJsonDb.get_by_attr(id=pid).sheet_moved_once is False


def test_rekind_from_changes_only_that_spreadsheet_and_kind(world):
    h = world.hunt()
    pid = world.puzzle(h, "p")
    mine = SheetMovesDb.record_done(h, pid, "move", "F90", "11", "own", "X", "1", T0)
    stub = SheetMovesDb.schedule(h, pid, "stub", "F90", "", T0, from_kind="own", replace=False)
    other_file = SheetMovesDb.record_done(h, pid, "move", "ELSE90", "12", "own", "X", "2", T0)
    other_kind = SheetMovesDb.record_done(h, pid, "move", "F90", "13", "", "X", "3", T0)

    assert SheetMovesDb.rekind_from(h, "F90", "own", "group") == 2

    def kind(move_id):
        return _one("SELECT from_kind FROM sheet_moves WHERE id = %s", (move_id,))[0]
    assert [kind(m) for m in (mine, stub, other_file, other_kind)] == [
        "group", "group", "own", ""]


def test_the_board_query_gives_each_group_its_file_its_last_edit_and_who_shares_it(world):
    import asyncio

    from bot.web import data
    h = world.hunt()
    first, second, none = world.group(h, "Alley"), world.group(h, "Big Top"), world.group(h, "Bare")
    for g in (first, second):
        TagGroupJsonDb.set_file(g, "SHARED90")
    SheetFilesDb.make_group(h, "SHARED90", first, False)
    SheetFilesDb.mark_edited("SHARED90", T0)
    TagGroupJsonDb.set_url(second, "https://a.ex/big-top")

    by_id = {g["id"]: g for g in asyncio.run(data.get_all_tag_groups(h))}

    for g in (first, second):
        assert by_id[g]["file_id"] == "SHARED90"
        assert by_id[g]["file_url"] == "https://docs.google.com/spreadsheets/d/SHARED90"
        assert by_id[g]["file_edit_at"].startswith("2026-12-25T10:00:00")
        assert by_id[g]["file_groups"] == ["Alley", "Big Top"]
    assert (by_id[none]["file_id"], by_id[none]["file_url"], by_id[none]["file_edit_at"],
            by_id[none]["file_groups"]) == ("", None, None, [])
    assert (by_id[first]["page_url"], by_id[second]["page_url"]) == (None, "https://a.ex/big-top")
    # One row per group: the join to sheet_files must not multiply them.
    assert len(by_id) == 3


def test_the_puzzle_query_marks_a_tab_in_a_groups_file_even_when_no_group_names_it(world):
    import asyncio

    from bot.web import data
    h = world.hunt()
    orphan = world.puzzle(h, "left behind", "ORPHAN90")
    own = world.puzzle(h, "own", "OWN90Q")
    _exec("UPDATE puzzles SET google_page_id = '11' WHERE id IN (%s, %s)", (orphan, own))
    SheetFilesDb.make_group(h, "ORPHAN90", 12345, False)       # its group has since gone

    hunt = {"id": h, "google_sheet_id": "HUNT90-0", "solved_sheet_id": ""}
    by_id = {p["id"]: p for p in asyncio.run(data.get_hunt_puzzles(hunt, None))}

    assert by_id[orphan]["sheet_file"] == {"kind": "group", "file_id": "ORPHAN90", "groups": []}
    assert by_id[own]["sheet_file"] == {"kind": "own", "file_id": "OWN90Q", "groups": []}


def test_shared_unassigned_sheet_defaults_on_is_set_and_survives_a_whole_commit(world):
    from bot.store import HuntJsonDb
    h = world.hunt()
    stale = HuntJsonDb.get_by_attr(id=h)
    assert stale.shared_unassigned_sheet is True          # the column's default

    HuntJsonDb.set_shared_unassigned_sheet(h, False)
    assert HuntJsonDb.get_by_attr(id=h).shared_unassigned_sheet is False

    stale.url = "https://example.com/changed"             # a copy read before, saved whole
    HuntJsonDb.commit(stale)
    assert HuntJsonDb.get_by_attr(id=h).shared_unassigned_sheet is False

    HuntJsonDb.set_shared_unassigned_sheet(h, True)
    assert HuntJsonDb.get_by_attr(id=h).shared_unassigned_sheet is True
