"""sheet_files storage against the real schema (LIVE puzzlebot_test; needs
migration 087). Each test makes its own hunts and puzzles and removes them in a
finally, as tests/test_activity_slots_live_db.py.

SheetFilesDb.sync_hunt makes a hunt's rows match hunts.google_sheet_id,
hunts.solved_sheet_id and puzzles.google_sheet_id; a 'group' row is never its to
touch (sheet engine stage 1)."""
import pytest

from bot.store import SheetFilesDb, mydb

GUILD_SNOWFLAKE = 990000000000000087


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


class _World:
    def __init__(self):
        self.guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)",
                           (GUILD_SNOWFLAKE, "sheet files live test"))
        self.hunts = []

    def hunt(self, main="", solved="", archived=0):
        h = _exec("INSERT INTO hunts (name, guild_id, archived, google_sheet_id, solved_sheet_id) "
                  "VALUES (%s, %s, %s, %s, %s)",
                  (f"sheet files {len(self.hunts)}", self.guild, archived, main, solved))
        self.hunts.append(h)
        return h

    def puzzle(self, hunt_id, name, sheet=""):
        return _exec("INSERT INTO puzzles (name, hunt_id, google_sheet_id) VALUES (%s, %s, %s)",
                     (name, hunt_id, sheet))

    def close(self):
        for h in self.hunts:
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


def _kinds(hunt_id):
    return {r["spreadsheet_id"]: r["kind"] for r in SheetFilesDb.for_hunt(hunt_id)}


def test_sync_adds_the_hunt_solved_and_own_rows(world):
    h = world.hunt("H87", "S87")
    world.puzzle(h, "a", "A87")
    world.puzzle(h, "b", "B87")
    world.puzzle(h, "no file")

    assert SheetFilesDb.sync_hunt(h) == (4, 0)

    assert _kinds(h) == {"H87": "hunt", "S87": "solved", "A87": "own", "B87": "own"}
    assert SheetFilesDb.kind_of(h, "A87") == "own"
    assert SheetFilesDb.kind_of(h, "H87") == "hunt"


def test_sync_is_idempotent(world):
    h = world.hunt("H87", "S87")
    world.puzzle(h, "a", "A87")
    SheetFilesDb.sync_hunt(h)

    assert SheetFilesDb.sync_hunt(h) == (0, 0)
    assert len(SheetFilesDb.for_hunt(h)) == 3


def test_minis_sharing_a_file_give_one_row(world):
    h = world.hunt("H87")
    for name in ("parent", "mini 1", "mini 2"):
        world.puzzle(h, name, "A87")

    assert SheetFilesDb.sync_hunt(h) == (2, 0)
    assert _kinds(h) == {"H87": "hunt", "A87": "own"}


def test_sync_removes_the_row_of_a_file_that_has_gone(world):
    h = world.hunt("H87")
    keep = world.puzzle(h, "keep", "A87")
    gone = world.puzzle(h, "gone", "B87")
    SheetFilesDb.sync_hunt(h)
    _exec("UPDATE puzzles SET google_sheet_id = '' WHERE id = %s", (gone,))

    assert SheetFilesDb.sync_hunt(h) == (0, 1)
    assert _kinds(h) == {"H87": "hunt", "A87": "own"}
    assert keep


def test_a_solved_sheet_removed_from_the_hunt_loses_its_row(world):
    h = world.hunt("H87", "S87")
    SheetFilesDb.sync_hunt(h)
    _exec("UPDATE hunts SET solved_sheet_id = '' WHERE id = %s", (h,))

    assert SheetFilesDb.sync_hunt(h) == (0, 1)
    assert _kinds(h) == {"H87": "hunt"}


def test_a_solved_sheet_equal_to_the_main_one_is_one_hunt_row(world):
    h = world.hunt("H87", "H87")

    SheetFilesDb.sync_hunt(h)

    assert _kinds(h) == {"H87": "hunt"}


def test_a_puzzle_recorded_on_the_hunts_own_spreadsheet_is_not_an_own_file(world):
    h = world.hunt("H87", "S87")
    world.puzzle(h, "odd", "H87")
    world.puzzle(h, "odder", "S87")

    SheetFilesDb.sync_hunt(h)

    assert _kinds(h) == {"H87": "hunt", "S87": "solved"}


def test_two_hunts_may_record_the_same_spreadsheet(world):
    h1, h2 = world.hunt("SHARED87"), world.hunt("SHARED87")
    world.puzzle(h1, "a", "A87")

    SheetFilesDb.sync_hunt(h1)
    SheetFilesDb.sync_hunt(h2)

    assert _kinds(h1) == {"SHARED87": "hunt", "A87": "own"}
    assert _kinds(h2) == {"SHARED87": "hunt"}          # and not h1's puzzle file


def test_a_group_row_survives_and_blocks_an_own_row(world):
    h = world.hunt("H87")
    _exec("INSERT INTO sheet_files (hunt_id, spreadsheet_id, kind) VALUES (%s, 'G87', 'group')", (h,))
    _exec("INSERT INTO sheet_files (hunt_id, spreadsheet_id, kind) VALUES (%s, 'EMPTYG87', 'group')", (h,))
    world.puzzle(h, "in the group file", "G87")

    assert SheetFilesDb.sync_hunt(h) == (1, 0)          # only the hunt's own row is new

    # G87 stays a group's file; EMPTYG87, with no puzzle in it yet, is not removed.
    assert _kinds(h) == {"G87": "group", "EMPTYG87": "group", "H87": "hunt"}


def test_empty_and_null_ids_make_no_rows(world):
    h = world.hunt("", "")
    _exec("UPDATE hunts SET google_sheet_id = NULL WHERE id = %s", (h,))
    world.puzzle(h, "no file")

    assert SheetFilesDb.sync_hunt(h) == (0, 0)
    assert SheetFilesDb.for_hunt(h) == []


def test_kind_of_unknown_is_none(world):
    h = world.hunt("H87")
    SheetFilesDb.sync_hunt(h)

    assert SheetFilesDb.kind_of(h, "NOPE87") is None
    assert SheetFilesDb.kind_of(h, "") is None


def test_deleting_the_hunt_deletes_its_rows(world):
    h = world.hunt("H87", "S87")
    SheetFilesDb.sync_hunt(h)
    _exec("DELETE FROM hunts WHERE id = %s", (h,))

    assert SheetFilesDb.for_hunt(h) == []


def test_live_hunt_ids_leaves_archived_hunts_out(world):
    live, old = world.hunt("H87"), world.hunt("O87", archived=1)

    ids = SheetFilesDb.live_hunt_ids()

    assert live in ids and old not in ids


def test_a_file_that_changes_kind_is_recorded_under_its_new_kind(world):
    """A puzzle's own file that the hunt then names as its solved spreadsheet:
    the row must become 'solved', not stay 'own' behind an ignored insert."""
    h = world.hunt("H87")
    world.puzzle(h, "a", "A87")
    SheetFilesDb.sync_hunt(h)
    assert _kinds(h) == {"H87": "hunt", "A87": "own"}
    _exec("UPDATE hunts SET solved_sheet_id = 'A87' WHERE id = %s", (h,))

    assert SheetFilesDb.sync_hunt(h) == (1, 1)

    assert _kinds(h) == {"H87": "hunt", "A87": "solved"}


def test_the_migrations_backfill_makes_the_rows_a_sync_would(world):
    """087's three INSERTs, run again for hunts made after it, leave exactly the
    rows sync_hunt wants: a sync straight afterwards changes nothing."""
    import pathlib

    from migrate import split_statements
    h1 = world.hunt("H87", "S87")
    h2 = world.hunt("SAME87", "SAME87")           # solved == main
    world.puzzle(h1, "a", "A87")
    world.puzzle(h1, "mini of a", "A87")
    world.puzzle(h1, "on the hunt sheet", "H87")
    world.puzzle(h1, "on the solved sheet", "S87")
    world.puzzle(h1, "no file")
    world.puzzle(h2, "b", "B87")
    sql = pathlib.Path("migrations/087_sheet_files.sql").read_text()
    inserts = [s for s in split_statements(sql) if s.upper().startswith("INSERT")]
    assert len(inserts) == 3

    for statement in inserts:
        _exec(statement)

    assert _kinds(h1) == {"H87": "hunt", "S87": "solved", "A87": "own"}
    assert _kinds(h2) == {"SAME87": "hunt", "B87": "own"}
    assert SheetFilesDb.sync_hunt(h1) == (0, 0)
    assert SheetFilesDb.sync_hunt(h2) == (0, 0)


def test_the_table_collates_as_the_columns_it_is_joined_to():
    cur = mydb.cursor()
    cur.execute(
        "SELECT table_name, collation_name FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND ((table_name = 'sheet_files' AND column_name = 'spreadsheet_id') "
        "OR (table_name = 'puzzles' AND column_name = 'google_sheet_id'))")
    found = {str(t): str(c) for t, c in cur.fetchall()}
    cur.close()
    assert found["sheet_files"] == found["puzzles"]
