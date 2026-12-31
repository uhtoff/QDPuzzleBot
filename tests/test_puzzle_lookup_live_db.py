"""find_puzzle_by_sheet against the real schema (LIVE puzzlebot_test)."""
import asyncio

from bot.store import PuzzleJsonDb, mydb
from bot.web import data

GUILD_SNOW = 990000000000000061


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _puzzle(hunt, name, page, *, sheet="", solved_sheet=0):
    return _exec(
        "INSERT INTO puzzles (name, hunt_id, google_sheet_id, google_page_id, "
        "on_solved_sheet) VALUES (%s,%s,%s,%s,%s)",
        (name, hunt, sheet, page, solved_sheet))


def _find(sheet, gid):
    return asyncio.run(data.find_puzzle_by_sheet(sheet, gid))


def _id(found):
    return None if found is None else found["puzzle"]["id"]


def test_find_puzzle_by_sheet_against_the_real_schema():
    guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)", (GUILD_SNOW, "t2 lookup"))
    try:
        tabs = _exec("INSERT INTO hunts (name, guild_id, archived, google_sheet_id, solved_sheet_id) "
                     "VALUES (%s,%s,0,%s,%s)", ("t2 tabs", guild, "T2LIVE", "T2SOLVED"))
        files = _exec("INSERT INTO hunts (name, guild_id, archived, google_sheet_id, solved_sheet_id) "
                      "VALUES (%s,%s,0,%s,%s)", ("t2 files", guild, "T2FLIVE", ""))
        on_live = _puzzle(tabs, "on live", "500")
        on_solved = _puzzle(tabs, "on solved", "500", solved_sheet=1)
        meta = _puzzle(tabs, "minimeta", "600")
        mini = _puzzle(tabs, "mini", "601")
        own_file = _puzzle(files, "own file", "0", sheet="T2OWNFILE")
        own_mini = _puzzle(files, "own mini", "0", sheet="T2MINIFILE")
        # A mini is found by its hidden subpuzzle tag, the only record of its parent.
        for target, child in ((meta, mini), (own_file, own_mini)):
            hidden = _exec("INSERT INTO tag_group (hunt_id, target_puzzle_id, type) VALUES "
                           "((SELECT hunt_id FROM puzzles WHERE id = %s), %s, 'Minimeta')", (target, target))
            _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s,%s,'subpuzzle')",
                  (hidden, child))

        # Same gid on two spreadsheets: each matches only via its own location.
        assert _id(_find("T2LIVE", 500)) == on_live
        assert _id(_find("T2SOLVED", 500)) == on_solved
        # Wrong gid / no gid in tabs mode / unknown sheet -> nothing.
        assert _find("T2LIVE", 999) is None
        assert _find("T2LIVE", None) is None
        assert _find("T2NOPE", 500) is None
        # A mini's tab resolves to its parent minimeta.
        assert _id(_find("T2LIVE", 601)) == meta
        assert _id(_find("T2LIVE", 600)) == meta
        # Files mode: sheet id alone, gid ignored; a mini's own file -> its parent.
        assert _id(_find("T2OWNFILE", None)) == own_file
        assert _id(_find("T2OWNFILE", 12345)) == own_file
        assert _id(_find("T2MINIFILE", None)) == own_file
        # By id (the dashboard drawer): the puzzle itself, a mini -> its minimeta,
        # with its hunt; an unknown id -> nothing.
        by_id = lambda pid: asyncio.run(data.find_puzzle_by_id(pid))  # noqa: E731
        assert _id(by_id(on_live)) == on_live
        assert by_id(on_live)["hunt"]["id"] == tabs
        assert _id(by_id(mini)) == meta
        assert by_id(987654321) is None
        # The hunt row comes back with the match.
        assert _find("T2LIVE", 500)["hunt"]["id"] == tabs
        # The kind of file each match's tab is in (what the extension's rule is
        # picked from): the hunt's spreadsheet, its solved one, a file of its own.
        assert _find("T2LIVE", 500)["file_kind"] == "hunt"
        assert _find("T2SOLVED", 500)["file_kind"] == "solved"
        assert _find("T2OWNFILE", None)["file_kind"] == "own"
        assert by_id(own_file)["file_kind"] == "own"

        # A GROUP's file (sheet_files kind 'group') holds several puzzles, so the
        # spreadsheet alone names none of them: the tab decides, as on the hunt's
        # spreadsheet. Without this every tab of the file resolved to the same
        # puzzle (the lowest id), and the chat panel showed the wrong puzzle.
        _exec("INSERT INTO sheet_files (hunt_id, spreadsheet_id, kind) VALUES (%s, 'T2GROUP', 'group')",
              (files,))
        plum_meta = _puzzle(files, "plum meta", "700", sheet="T2GROUP")
        feeder = _puzzle(files, "feeder", "701", sheet="T2GROUP")
        assert _id(_find("T2GROUP", 700)) == plum_meta
        assert _id(_find("T2GROUP", 701)) == feeder
        assert _find("T2GROUP", 701)["file_kind"] == "group"
        assert _find("T2GROUP", 999) is None           # a tab that is nobody's
        assert _find("T2GROUP", None) is None          # no tab in the address
        assert by_id(feeder)["file_kind"] == "group"
        # One sheet_files read per lookup of a filed puzzle, not two (this runs
        # on every tab the extension looks up).
        from unittest.mock import patch as _patch
        real = data.sheet_file_kind
        seen = []

        async def counted(hunt_id, spreadsheet_id):
            seen.append(spreadsheet_id)
            return await real(hunt_id, spreadsheet_id)
        with _patch("bot.web.data.sheet_file_kind", counted):
            assert _id(_find("T2OWNFILE", None)) == own_file
            assert _id(_find("T2GROUP", 701)) == feeder
            assert _id(_find("T2LIVE", 500)) == on_live
        assert seen == ["T2OWNFILE", "T2GROUP"]
        # The same spreadsheet id recorded as a group's file in ANOTHER hunt
        # changes nothing here: an own file is still matched on the file alone.
        _exec("INSERT INTO sheet_files (hunt_id, spreadsheet_id, kind) VALUES (%s, 'T2OWNFILE', 'group')",
              (tabs,))
        assert _id(_find("T2OWNFILE", 12345)) == own_file
    finally:
        _exec("DELETE FROM tags WHERE tag_group_id IN (SELECT id FROM tag_group WHERE hunt_id IN "
              "(SELECT id FROM hunts WHERE guild_id = %s))", (guild,))
        _exec("DELETE FROM tag_group WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM puzzles WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM hunts WHERE guild_id = %s", (guild,))
        _exec("DELETE FROM guilds WHERE id = %s", (guild,))


def test_find_in_group_by_names_folds_case_and_accents_as_the_duplicate_rule_does():
    """The comparison behind "Plum is already in this group" is the column's
    collation; the in-memory tests only imitate it."""
    guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)", (GUILD_SNOW + 1, "kept"))
    try:
        hunt = _exec("INSERT INTO hunts (name, guild_id, archived) VALUES (%s,%s,0)", ("kept", guild))
        group = _exec("INSERT INTO tag_group (hunt_id, type) VALUES (%s, 'Group')", (hunt,))
        other = _exec("INSERT INTO tag_group (hunt_id, type) VALUES (%s, 'Group')", (hunt,))

        def member(name, edge="none", group_id=group):
            puzzle = _puzzle(hunt, name, "0")
            _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s,%s,%s)",
                  (group_id, puzzle, edge))
            return puzzle

        accented = member("PL\u00daM")
        suffixed = member("plum - meta")
        member("Plumage")
        member("Plum", group_id=other)
        member("Plum", "subpuzzle")          # a mini is never offered
        found = PuzzleJsonDb.find_in_group_by_names(group, ["Plum", "Plum - meta"])
        assert [p.id for p in found] == [accented, suffixed]
    finally:
        _exec("DELETE FROM tags WHERE tag_group_id IN (SELECT id FROM tag_group WHERE hunt_id IN "
              "(SELECT id FROM hunts WHERE guild_id = %s))", (guild,))
        _exec("DELETE FROM tag_group WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM puzzles WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM hunts WHERE guild_id = %s", (guild,))
        _exec("DELETE FROM guilds WHERE id = %s", (guild,))
