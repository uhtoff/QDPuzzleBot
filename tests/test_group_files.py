"""A group's file (sheet engine stage 4).

A group's file is the spreadsheet its target puzzle's tab is in, once the group
has been collected. It holds many puzzles' tabs and often several groups'. So a
puzzle in one does not own the file: deleting or renaming the puzzle leaves the
file, solving moves its tab (not the file), and the file goes to the Solved
folder only when every group whose file it is has a solved target.

Hunt 10 is a files hunt (folders FOLDER / SOLVEDFOLDER). "PLUM" is Plum's file:
    100 Plum Meta, 11 Hall, 12 Hall notes (extra), 21 Left, 31 Right (Hall's
    subpuzzles), 41 Kid, 51 Done (solved), 52 Done notes.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from bot.core import sheet_location as loc
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle, make_round
from tests.test_files_mode_create import Recorder, _cog, _files_hunt, _sheet
from tests.test_files_mode_lifecycle import (GREEN, PROG, SOL, _bgs, _logged_cog, _props,
                                             _svc_with, _values)

SERVICE = "bot.core.puzzle_service"
PLUM = "PLUM"


def _in_plum(id, name, page, *, solved=False, mini_of=None, extras=(), **kw):
    p = make_puzzle(id=id, name=name, solved=solved, mini_of=mini_of,
                    solution="ANS" if solved else None, **kw)
    p.google_sheet_id, p.google_page_id, p.shared_file = PLUM, str(page), True
    p.on_solved_sheet = False
    p.additional_sheets = [
        AdditionalSheetData(id=900 + n, puzzle_id=id, puzzle_name="notes",
                            google_page_id=str(extra), google_sheet_id=PLUM)
        for n, extra in enumerate(extras)]
    return p


def _plum_puzzles():
    meta = _in_plum(100, "Plum Meta", 100, is_target=True)
    hall = _in_plum(1, "Hall", 11, extras=(12,))
    left = _in_plum(2, "Left", 21, mini_of=1)
    right = _in_plum(3, "Right", 31, mini_of=1)
    kid = _in_plum(4, "Kid", 41)
    done = _in_plum(5, "Done", 51, solved=True, extras=(52,))
    return meta, hall, left, right, kid, done


PLUM_TABS = [_sheet(100, "Plum Meta", 0), _sheet(11, "Hall", 1), _sheet(12, "Hall notes", 2),
             _sheet(21, "Left", 3), _sheet(31, "Right", 4), _sheet(41, "Kid", 5),
             _sheet(51, "Done", 6), _sheet(52, "Done notes", 7)]


# --- the questions --------------------------------------------------------------

def test_has_own_file_is_false_for_a_group_file_a_subpuzzle_and_a_tab():
    own = make_puzzle(id=1)
    own.google_sheet_id = "OWN"
    in_group = _in_plum(2, "Hall", 11)
    mini = make_puzzle(id=3, mini_of=1)
    mini.google_sheet_id = "OWN"
    tab = make_puzzle(id=4)

    assert [loc.has_own_file(p) for p in (own, in_group, mini, tab)] == [
        True, False, False, False]
    assert [loc.in_group_file(p) for p in (own, in_group, mini, tab)] == [
        False, True, False, False]


def test_file_kind_reads_the_puzzles_own_flag_when_no_kind_was_looked_up():
    hunt = make_hunt(sheet_mode="files")
    in_group = _in_plum(2, "Hall", 11)
    assert loc.file_kind(hunt, in_group) == "group"
    # A kind the caller looked up wins either way.
    assert loc.file_kind(hunt, in_group, recorded="own") == "own"
    assert loc.lookup_sheet_mode(loc.file_kind(hunt, in_group)) == "tabs"


def test_a_mock_puzzle_is_never_read_as_being_in_a_group_file():
    """shared_file on a MagicMock is a truthy Mock: the questions test `is True`."""
    assert loc.in_group_file(MagicMock(google_sheet_id="X")) is False
    assert loc.has_own_file(MagicMock(google_sheet_id="X", mini_of=None)) is True


# --- delete and rename: the file is not the puzzle's ----------------------------

@patch(f"{SERVICE}.TagGroupJsonDb")
@patch(f"{SERVICE}.PuzzleJsonDb")
def test_delete_in_a_group_file_removes_only_the_tab(PuzzleDb, TagGroupDb):
    cog = _cog()
    cog.sheet_list = AsyncMock(return_value={"sheets": PLUM_TABS})
    cog.delete_sheet = AsyncMock()
    cog.delete_sheet_tab = AsyncMock()
    PuzzleDb.get_minis.return_value = []
    svc = _svc_with(cog)
    svc.refresh_targets = AsyncMock(return_value=[])
    svc._delete_additional_sheet = AsyncMock()
    hall = _in_plum(1, "Hall", 11, extras=(12,))

    asyncio.run(svc.delete_puzzle(None, _files_hunt(), hall))

    cog.delete_file.assert_not_awaited()
    cog.delete_sheet.assert_awaited_once_with("11", PLUM)
    # Its extra is not swept away with a file: its tab is removed on its own.
    svc._delete_additional_sheet.assert_awaited_once()


@patch(f"{SERVICE}.TagGroupJsonDb")
@patch(f"{SERVICE}.PuzzleJsonDb")
def test_rename_in_a_group_file_leaves_the_file_name(PuzzleDb, TagGroupDb):
    rec = Recorder(sheets_by_id={PLUM: PLUM_TABS})
    cog = _logged_cog(rec)
    TagGroupDb.get_by_attr.return_value = None
    PuzzleDb.get_minis.return_value = []
    kid = _in_plum(4, "Kid", 41)

    rec.run(_svc_with(cog).rename_puzzle(None, _files_hunt(), kid, "Goat"))

    cog.rename_file.assert_not_awaited()
    assert [c[1] for c in rec.batches] == [PLUM]
    assert _props(rec.batches[0][2], "title") == [("41", "Goat")]


# --- the cog: solve and unsolve placement ---------------------------------------

def test_solve_in_a_group_file_greens_the_tab_and_sends_it_to_the_end_no_drive():
    rec = Recorder(sheets_by_id={PLUM: PLUM_TABS})
    cog = _logged_cog(rec)
    kid = _in_plum(4, "Kid", 41)
    kid.solution = "GOAT"

    rec.run(cog.move_puzzle_to_solved_sheet(kid, hunt=_files_hunt()))

    assert [c[0] for c in rec.calls] == ["get", "batch"]
    body = rec.batches[0][2]
    assert rec.batches[0][1] == PLUM
    assert _values(body)[("41", SOL)] == "GOAT" and _values(body)[("41", PROG)] == "Solved"
    assert _bgs(body) == [("41", GREEN)]
    assert _props(body, "index") == [("41", 8)]            # the end of the file
    # The file is not this puzzle's to move.
    cog.move_file.assert_not_awaited()
    assert (kid.google_sheet_id, kid.google_page_id) == (PLUM, "41")


def test_unsolve_in_a_group_file_moves_the_tab_to_the_index_given_no_drive():
    rec = Recorder(sheets_by_id={PLUM: PLUM_TABS})
    cog = _logged_cog(rec)
    done = _in_plum(5, "Done", 51, solved=True, extras=(52,))

    rec.run(cog.restore_puzzle_from_solved_sheet(done, restore_index=6, hunt=_files_hunt()))

    body = rec.batches[0][2]
    assert rec.batches[0][1] == PLUM
    assert _props(body, "index") == [("52", 6), ("51", 6)]   # main tab last: it ends first
    cog.move_file.assert_not_awaited()


def test_move_tabs_to_index_keeps_the_order_given():
    rec = Recorder(sheets_by_id={PLUM: PLUM_TABS})
    cog = _cog()

    rec.run(cog.move_tabs_to_index(PLUM, ["21", "31"]))
    assert _props(rec.batches[0][2], "index") == [("21", 8), ("31", 8)]    # each lands last

    rec.run(cog.move_tabs_to_index(PLUM, ["21", "", "31"], 3))
    assert _props(rec.batches[1][2], "index") == [("31", 3), ("21", 3)]    # first sent last

    before = len(rec.calls)
    rec.run(cog.move_tabs_to_index(PLUM, []))
    assert len(rec.calls) == before


def test_a_puzzle_that_already_names_a_file_gets_a_tab_there_in_a_files_hunt():
    rec = Recorder(sheets_by_id={PLUM: PLUM_TABS})
    cog = _cog()
    cog.update_puzzle_info = AsyncMock()
    new = make_puzzle(id=0, name="Newcomer")
    new.google_sheet_id, new.shared_file = PLUM, True

    rec.run(cog.create_puzzle_spreadsheet(new, index=6, hunt=_files_hunt()))

    cog.copy_template.assert_not_awaited()                 # no file of its own
    adds = [r["addSheet"]["properties"] for c in rec.batches for r in c[2]["requests"]
            if "addSheet" in r]
    assert [c[1] for c in rec.batches][0] == PLUM
    assert adds == [{"title": "Newcomer", "index": 6}]


def test_a_new_tab_in_a_group_file_with_nothing_solved_is_appended():
    rec = Recorder(sheets_by_id={PLUM: PLUM_TABS})
    cog = _cog()
    cog.update_puzzle_info = AsyncMock()
    new = make_puzzle(id=0, name="Newcomer")
    new.google_sheet_id, new.shared_file = PLUM, True

    rec.run(cog.create_puzzle_spreadsheet(new, index=None, hunt=_files_hunt()))

    adds = [r["addSheet"]["properties"] for c in rec.batches for r in c[2]["requests"]
            if "addSheet" in r]
    assert adds == [{"title": "Newcomer"}]                 # no index: Sheets appends


# --- the service ----------------------------------------------------------------

class _World:
    """The service with its stores patched and a mocked Sheets cog. Puzzles are
    served by id; minis by parent."""

    def __init__(self, puzzles=None, hunt=None):
        from bot.core.puzzle_service import PuzzleService

        self.hunt = hunt or _files_hunt()
        self.puzzles = list(puzzles if puzzles is not None else _plum_puzzles())
        self.cog = MagicMock()
        self.cog.sheet_list = AsyncMock(return_value={"sheets": PLUM_TABS})
        self.cog.spreadsheet_of = lambda obj: obj.google_sheet_id or "REF"
        for name in ("mark_solved_in_place", "mark_unsolved_in_place",
                     "move_puzzle_to_solved_sheet", "restore_puzzle_from_solved_sheet",
                     "move_tabs_to_index", "move_file"):
            setattr(self.cog, name, AsyncMock())
        bot = MagicMock()
        bot.get_cog.return_value = self.cog
        self.svc = PuzzleService(bot)
        self._patchers = [patch(f"{SERVICE}.{n}") for n in
                          ("PuzzleJsonDb", "SheetFilesDb", "SheetMovesDb", "TagGroupJsonDb")]

    def by_id(self, pid):
        return next((p for p in self.puzzles if p.id == pid), None)

    def __enter__(self):
        self.pdb, self.files, self.moves, self.gdb = [p.start() for p in self._patchers]
        self.pdb.get_all_from_hunt.return_value = self.puzzles
        self.pdb.get_by_attr.side_effect = lambda **kw: self.by_id(kw.get("id"))
        self.pdb.get_minis.side_effect = lambda pid: [
            p for p in self.puzzles if p.mini_of == pid]
        self.files.kind_of.return_value = "own"
        return self

    def __exit__(self, *exc):
        for p in self._patchers:
            p.stop()


@pytest.mark.asyncio
async def test_open_index_is_the_first_tab_of_a_solved_top_level_puzzle():
    with _World() as w:
        assert await w.svc._group_file_open_index(w.cog, w.hunt, PLUM) == 6
        # Leaving out the puzzle being unsolved: nothing solved is left, so the end.
        assert await w.svc._group_file_open_index(w.cog, w.hunt, PLUM, exclude_id=5) is None


@pytest.mark.asyncio
async def test_open_index_counts_a_solved_puzzles_subpuzzles_but_not_a_solved_subpuzzle():
    with _World() as w:
        w.by_id(5).solved = False                     # Done is open again
        w.by_id(2).solved = True                      # Left, a solved SUBpuzzle of open Hall
        assert await w.svc._group_file_open_index(w.cog, w.hunt, PLUM) is None
        w.by_id(1).solved = True                      # Hall itself: its whole block counts
        assert await w.svc._group_file_open_index(w.cog, w.hunt, PLUM) == 1


@pytest.mark.asyncio
async def test_solving_a_puzzle_takes_its_subpuzzles_tabs_to_the_end_after_it():
    with _World() as w:
        hall = w.by_id(1)
        w.by_id(3).solved = True                      # Right is solved: it follows Left
        await w.svc._solve_in_group_file(w.cog, w.hunt, hall)

        w.cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(hall, hunt=w.hunt)
        w.cog.move_tabs_to_index.assert_awaited_once_with(PLUM, ["21", "31"])
        w.cog.mark_solved_in_place.assert_not_awaited()


@pytest.mark.asyncio
async def test_solving_a_subpuzzle_greens_its_tab_where_it_is():
    with _World() as w:
        await w.svc._solve_in_group_file(w.cog, w.hunt, w.by_id(2))

        w.cog.mark_solved_in_place.assert_awaited_once_with(w.by_id(2))   # no index: no move
        w.cog.move_puzzle_to_solved_sheet.assert_not_awaited()
        w.cog.move_tabs_to_index.assert_not_awaited()


@pytest.mark.asyncio
async def test_unsolving_brings_the_block_back_before_the_solved_tabs():
    with _World() as w:
        hall = w.by_id(1)
        hall.solved = True
        # Hall's block is at the end now; Done (51, 52) is the other solved puzzle.
        w.cog.sheet_list.return_value = {"sheets": [
            _sheet(100, "Plum Meta", 0), _sheet(41, "Kid", 1), _sheet(51, "Done", 2),
            _sheet(52, "Done notes", 3), _sheet(11, "Hall", 4), _sheet(12, "Hall notes", 5),
            _sheet(21, "Left", 6), _sheet(31, "Right", 7)]}

        await w.svc._unsolve_in_group_file(w.cog, w.hunt, hall)

        w.cog.restore_puzzle_from_solved_sheet.assert_awaited_once_with(
            hall, restore_index=2, hunt=w.hunt)
        # After Hall and its one extra: index 2 + 2.
        w.cog.move_tabs_to_index.assert_awaited_once_with(PLUM, ["21", "31"], 4)


@pytest.mark.asyncio
async def test_unsolving_with_nothing_else_solved_moves_no_tab():
    with _World() as w:
        done = w.by_id(5)
        await w.svc._unsolve_in_group_file(w.cog, w.hunt, done)

        w.cog.restore_puzzle_from_solved_sheet.assert_awaited_once_with(
            done, restore_index=None, hunt=w.hunt)
        w.cog.move_tabs_to_index.assert_not_awaited()


@pytest.mark.asyncio
async def test_unsolving_a_subpuzzle_ungreens_its_tab_where_it_is():
    with _World() as w:
        await w.svc._unsolve_in_group_file(w.cog, w.hunt, w.by_id(2))
        w.cog.mark_unsolved_in_place.assert_awaited_once_with(w.by_id(2))
        w.cog.restore_puzzle_from_solved_sheet.assert_not_awaited()


# --- the file's folder ----------------------------------------------------------

def _row(in_solved):
    return {"kind": "group", "in_solved_folder": 1 if in_solved else 0}


@pytest.mark.asyncio
async def test_the_file_goes_to_solved_when_its_one_target_is_solved_and_back():
    with _World() as w:
        plum = make_round(id=7, name="Plum", target_puzzle_id=100)
        w.gdb.groups_of_file.return_value = [plum]
        w.files.row_of.return_value = _row(False)
        w.by_id(100).solved = True

        await w.svc._settle_group_file_folder(w.hunt, PLUM)
        w.cog.move_file.assert_awaited_once_with(PLUM, "SOLVEDFOLDER", "FOLDER")
        w.files.set_in_solved_folder.assert_called_once_with(10, PLUM, True)

        w.cog.move_file.reset_mock()
        w.files.row_of.return_value = _row(True)
        w.by_id(100).solved = False
        await w.svc._settle_group_file_folder(w.hunt, PLUM)
        w.cog.move_file.assert_awaited_once_with(PLUM, "FOLDER", "SOLVEDFOLDER")
        w.files.set_in_solved_folder.assert_called_with(10, PLUM, False)


@pytest.mark.asyncio
async def test_shared_file_waits_for_every_target():
    """Two groups share the file. One target solved: it stays. Both: it moves."""
    second = _in_plum(200, "Big Top Meta", 200, is_target=True)
    with _World(puzzles=[*_plum_puzzles(), second]) as w:
        w.gdb.groups_of_file.return_value = [
            make_round(id=7, name="Plum", target_puzzle_id=100),
            make_round(id=8, name="Big Top", target_puzzle_id=200)]
        w.files.row_of.return_value = _row(False)
        w.by_id(100).solved = True

        await w.svc._settle_group_file_folder(w.hunt, PLUM)
        w.cog.move_file.assert_not_awaited()
        w.files.set_in_solved_folder.assert_not_called()

        second.solved = True
        await w.svc._settle_group_file_folder(w.hunt, PLUM)
        w.cog.move_file.assert_awaited_once_with(PLUM, "SOLVEDFOLDER", "FOLDER")


@pytest.mark.asyncio
async def test_settle_does_nothing_when_the_file_is_already_where_it_belongs():
    with _World() as w:
        w.gdb.groups_of_file.return_value = [make_round(id=7, target_puzzle_id=100)]
        w.files.row_of.return_value = _row(False)
        await w.svc._settle_group_file_folder(w.hunt, PLUM)
        w.cog.move_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_settle_leaves_a_file_that_is_not_a_groups_and_never_raises():
    with _World() as w:
        w.files.row_of.return_value = {"kind": "own", "in_solved_folder": 0}
        await w.svc._settle_group_file_folder(w.hunt, "OWN")
        w.cog.move_file.assert_not_awaited()

        w.files.row_of.side_effect = RuntimeError("db down")
        await w.svc._settle_group_file_folder(w.hunt, PLUM)      # logged, not raised


@pytest.mark.asyncio
async def test_a_failed_folder_move_is_not_recorded_as_moved():
    with _World() as w:
        w.gdb.groups_of_file.return_value = [make_round(id=7, target_puzzle_id=100)]
        w.files.row_of.return_value = _row(False)
        w.by_id(100).solved = True
        w.cog.move_file.side_effect = RuntimeError("Drive 500")

        await w.svc._settle_group_file_folder(w.hunt, PLUM)
        w.files.set_in_solved_folder.assert_not_called()


# --- making and joining a group's file ------------------------------------------

def _own_target(solved=False):
    target = make_puzzle(id=100, name="Plum Meta", is_target=True, solved=solved)
    target.google_sheet_id, target.google_page_id = "OWN100", "100"
    return target


@pytest.mark.asyncio
async def test_the_targets_own_file_becomes_the_groups_file():
    target = _own_target()
    with _World(puzzles=[target]) as w:
        plum = make_round(id=7, name="Plum", target_puzzle_id=100)
        w.gdb.groups_of_file.return_value = [plum]
        w.cog.rename_file = AsyncMock()

        result = await w.svc.ensure_group_file(w.hunt, plum)

        assert result == {"ok": True, "file_id": "OWN100", "made": True, "joined": False}
        w.files.make_group.assert_called_once_with(10, "OWN100", 7, False)
        w.gdb.set_file.assert_called_once_with(7, "OWN100")
        assert plum.google_sheet_id == "OWN100"
        # Nothing moved: the one call gives the file the group's name.
        # (set_*: the cog being pointed at the hunt, no request.)
        assert [c for c in w.cog.mock_calls if not c[0].startswith("set_")] == [
            call.rename_file("OWN100", "Plum")]


@pytest.mark.asyncio
async def test_becoming_a_group_file_rekinds_old_addresses():
    """Review finding F11: an old 'own' address of this file was matched on the
    spreadsheet alone, which would answer for every tab in a group's file."""
    with _World(puzzles=[_own_target()]) as w:
        await w.svc.ensure_group_file(w.hunt, make_round(id=7, target_puzzle_id=100))
        w.moves.rekind_from.assert_called_once_with(10, "OWN100", "own", "group")


@pytest.mark.asyncio
async def test_a_solved_targets_file_is_recorded_as_already_in_solved():
    with _World(puzzles=[_own_target(solved=True)]) as w:
        await w.svc.ensure_group_file(w.hunt, make_round(id=7, target_puzzle_id=100))
        w.files.make_group.assert_called_once_with(10, "OWN100", 7, True)


@pytest.mark.asyncio
async def test_a_target_already_in_a_groups_file_joins_that_file():
    """Big Top Meta was promoted inside Plum's file: Big Top's file is Plum's."""
    big_top_meta = _in_plum(200, "Big Top Meta", 200, is_target=True)
    with _World(puzzles=[*_plum_puzzles(), big_top_meta]) as w:
        w.files.kind_of.return_value = "group"
        w.files.row_of.return_value = _row(False)
        w.gdb.groups_of_file.return_value = []
        big_top = make_round(id=8, name="Big Top", target_puzzle_id=200)

        result = await w.svc.ensure_group_file(w.hunt, big_top)

        assert result == {"ok": True, "file_id": PLUM, "made": False, "joined": True}
        w.files.make_group.assert_not_called()          # Plum formed it; that stands
        w.moves.rekind_from.assert_not_called()
        w.gdb.set_file.assert_called_once_with(8, PLUM)


@pytest.mark.asyncio
async def test_a_group_that_has_a_file_keeps_it():
    with _World() as w:
        plum = make_round(id=7, target_puzzle_id=100)
        plum.google_sheet_id = PLUM
        assert await w.svc.ensure_group_file(w.hunt, plum) == {
            "ok": True, "file_id": PLUM, "made": False, "joined": False}
        w.gdb.set_file.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("change, reason", [
    # (A group with NO target is no longer refused: it gets a new file of its
    # own, tests/test_groups_mode.py. One whose target has gone still is.)
    (lambda t, g: setattr(g, "target_puzzle_id", 999), "group_no_target"),
    (lambda t, g: setattr(t, "google_sheet_id", ""), "target_not_in_a_file"),
    (lambda t, g: setattr(t, "mini_of", 5), "target_not_in_a_file"),
    (lambda t, g: setattr(t, "google_sheet_id", "REF"), "target_not_in_a_file"),
])
async def test_ensure_group_file_refusals_change_nothing(change, reason):
    target = _own_target()
    with _World(puzzles=[target]) as w:
        plum = make_round(id=7, target_puzzle_id=100)
        change(target, plum)
        assert await w.svc.ensure_group_file(w.hunt, plum) == {"ok": False, "reason": reason}
        w.files.make_group.assert_not_called()
        w.gdb.set_file.assert_not_called()


# --- the solve reaches the group-file rules -------------------------------------

@patch(f"{SERVICE}.SheetsJsonDb")
@patch(f"{SERVICE}.SheetFilesDb")
@patch(f"{SERVICE}.TagGroupJsonDb")
@patch(f"{SERVICE}.PuzzleJsonDb")
def test_solving_a_target_in_a_group_file_moves_its_tab_and_settles_the_file(
        PuzzleDb, TagGroupDb, FilesDb, SheetsDb):
    rec = Recorder(sheets_by_id={PLUM: PLUM_TABS})
    cog = _logged_cog(rec)
    meta = _in_plum(100, "Plum Meta", 100, is_target=True, tags=[7])
    plum = make_round(id=7, name="Plum", target_puzzle_id=100)
    plum.google_sheet_id = PLUM
    TagGroupDb.get_by_attr.return_value = plum
    TagGroupDb.get_minimeta_group.return_value = None
    TagGroupDb.groups_of_file.return_value = [plum]
    PuzzleDb.get_minis.return_value = []
    PuzzleDb.get_all_from_tag_group.return_value = [meta]
    PuzzleDb.get_by_attr.return_value = meta
    FilesDb.row_of.return_value = _row(False)
    svc = _svc_with(cog)

    rec.run(svc.solve(None, _files_hunt(), meta, "PLUMS"))

    assert meta.solved is True
    # The tab went to the end of the group's file; the FILE moved once, to
    # Solved, because its only target is now solved.
    moves = [c for c in rec.calls if c[0] == "move_file"]
    assert moves == [("move_file", PLUM, ("SOLVEDFOLDER", "FOLDER"))]
    tab_moves = [m for c in rec.batches for m in _props(c[2], "index")]
    assert ("100", 8) in tab_moves
    FilesDb.set_in_solved_folder.assert_called_once_with(10, PLUM, True)


@patch(f"{SERVICE}.SheetsJsonDb")
@patch(f"{SERVICE}.SheetFilesDb")
@patch(f"{SERVICE}.TagGroupJsonDb")
@patch(f"{SERVICE}.PuzzleJsonDb")
def test_solving_a_feeder_in_a_group_file_leaves_the_file_where_it_is(
        PuzzleDb, TagGroupDb, FilesDb, SheetsDb):
    rec = Recorder(sheets_by_id={PLUM: PLUM_TABS})
    cog = _logged_cog(rec)
    meta = _in_plum(100, "Plum Meta", 100, is_target=True)
    kid = _in_plum(4, "Kid", 41, tags=[7])
    plum = make_round(id=7, name="Plum", target_puzzle_id=100)
    plum.google_sheet_id = PLUM
    TagGroupDb.get_by_attr.return_value = plum
    TagGroupDb.get_minimeta_group.return_value = None
    TagGroupDb.groups_of_file.return_value = [plum]
    PuzzleDb.get_minis.return_value = []
    PuzzleDb.get_by_attr.return_value = meta          # the target: still unsolved
    FilesDb.row_of.return_value = _row(False)

    rec.run(_svc_with(cog).solve(None, _files_hunt(), kid, "GOAT"))

    assert kid.solved is True
    assert [c for c in rec.calls if c[0] == "move_file"] == []
    assert ("41", 8) in [m for c in rec.batches for m in _props(c[2], "index")]


# --- a new puzzle in a group that has a file ------------------------------------

def test_create_calls_use_the_groups_file_in_every_mode():
    """create_puzzle names the group's file on the new puzzle before the sheet
    is made, so the cog adds a tab there (pinned at the cog above). This pins
    the decision itself: a group with a file, and not the group's own target."""
    import inspect

    from bot.core.puzzle_service import PuzzleService
    source = inspect.getsource(PuzzleService.create_puzzle)
    assert "new_puzzle.google_sheet_id = group_file" in source
    assert "_group_file_open_index" in source


# --- the stub worker never takes a group's file ---------------------------------

@pytest.mark.asyncio
async def test_a_stub_row_never_deletes_a_file_that_became_a_groups():
    import datetime
    now = datetime.datetime(2026, 12, 25, 12, 0, tzinfo=datetime.timezone.utc)
    with _World() as w:
        w.cog.delete_file = AsyncMock()
        w.cog.delete_sheet_tab = AsyncMock()
        w.cog.sheet_list.return_value = {"sheets": [*PLUM_TABS, _sheet(500, "Moved", 8)]}
        w.pdb.get_by_attr.side_effect = lambda **kw: None       # no puzzle names it by id
        w.files.kind_of.return_value = "group"
        row = {"id": 70, "hunt_id": 10, "puzzle_id": None, "kind": "stub",
               "from_sheet_id": PLUM, "from_page_id": "500", "from_kind": "own",
               "old_pages": None, "due_at": now.replace(tzinfo=None), "attempts": 0}

        await w.svc._work_stub(w.hunt, row, now)

        w.cog.delete_file.assert_not_awaited()
        w.cog.delete_sheet_tab.assert_awaited_once_with("500", PLUM)   # only the stub tab
        assert w.moves.mark_done.call_args == call(70, "", "", now)


# --- reconcile ------------------------------------------------------------------

@pytest.mark.asyncio
async def test_reconcile_sends_a_group_file_puzzle_to_its_own_check():
    """Never the own-file check, which would rename and move the file for it."""
    with _World() as w:
        own = make_puzzle(id=60, name="Solo")
        own.google_sheet_id, own.google_page_id = "SOLO", "600"
        hall = w.by_id(1)
        w.pdb.get_all_from_hunt.return_value = [own, hall]
        w.gdb.get_all.return_value = []
        w.files.group_files.return_value = []
        for name in ("_reconcile_channel", "_reconcile_tabs", "_reconcile_own_file",
                     "_reconcile_group_file", "_collect_orphan_tabs"):
            setattr(w.svc, name, AsyncMock(return_value=[]))
        w.svc._folder_snapshot = AsyncMock(
            return_value={"found": {}, "present": {}, "missing": set()})
        w.svc._collect_orphan_channels = MagicMock()
        guild = MagicMock()
        guild.categories = []

        await w.svc.reconcile(guild, w.hunt, apply=True)

        assert [c.args[1] for c in w.svc._reconcile_own_file.await_args_list] == [own]
        assert [c.args[1] for c in w.svc._reconcile_group_file.await_args_list] == [hall]


@pytest.mark.asyncio
async def test_a_group_file_is_read_once_for_all_its_puzzles_and_a_missing_tab_is_found():
    from bot.core.reconcile import ReconcileReport
    with _World() as w:
        report, tabs = ReconcileReport(), {}
        kid, hall = w.by_id(4), w.by_id(1)
        kid.google_page_id = "4444"                    # not in the file
        first = await w.svc._reconcile_group_file(w.hunt, hall, tabs, report, apply=False)
        second = await w.svc._reconcile_group_file(w.hunt, kid, tabs, report, apply=False)

        assert first == []
        assert [(a.kind, a.target) for a in second] == [("tab_create", "Kid")]
        w.cog.sheet_list.assert_awaited_once_with(PLUM)


@pytest.mark.asyncio
async def test_an_unreadable_group_file_is_reported_once_and_nothing_is_recreated():
    from bot.core.reconcile import ReconcileReport
    with _World() as w:
        report, tabs = ReconcileReport(), {}
        w.cog.sheet_list.side_effect = RuntimeError("404")
        w.cog.add_new_puzzle_sheet = AsyncMock()
        for puzzle in (w.by_id(1), w.by_id(4)):
            assert await w.svc._reconcile_group_file(
                w.hunt, puzzle, tabs, report, apply=True) == []

        assert len(report.failures) == 1
        w.cog.sheet_list.assert_awaited_once()
        w.cog.add_new_puzzle_sheet.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("apply", [False, True])
async def test_a_group_file_in_the_wrong_folder_is_moved_only_on_apply(apply):
    from bot.core.reconcile import ReconcileReport
    with _World() as w:
        report = ReconcileReport()
        w.files.group_files.return_value = [
            {"spreadsheet_id": PLUM, "in_solved_folder": 1},      # recorded in Solved
            {"spreadsheet_id": "RIGHT", "in_solved_folder": 0},   # where it should be
            {"spreadsheet_id": "UNSEEN", "in_solved_folder": 1}]  # in neither listing
        check = {"found": {PLUM: ("Plum Meta", "FOLDER"), "RIGHT": ("Other", "FOLDER")}}

        await w.svc._reconcile_group_file_folders(w.hunt, check, report, apply=apply)

        assert [(a.kind, a.target) for a in report.actions] == [("file_move", "Plum Meta")]
        if apply:
            w.cog.move_file.assert_awaited_once_with(PLUM, "SOLVEDFOLDER", "FOLDER")
        else:
            w.cog.move_file.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("apply", [False, True])
@pytest.mark.parametrize("recorded,folder,both_solved,moves_to", [
    (0, "FOLDER", True, "SOLVEDFOLDER"),        # Drive refused the move: the record still says live
    (0, "SOLVEDFOLDER", True, None),            # moved, but saving that failed: leave it there
    (1, "SOLVEDFOLDER", False, "FOLDER"),       # one target of the two is not solved
])
async def test_reconcile_files_a_group_file_by_its_targets_not_by_the_record(
        recorded, folder, both_solved, moves_to, apply):
    from bot.core.reconcile import ReconcileReport
    second = _in_plum(200, "Big Top Meta", 200, is_target=True)
    with _World(puzzles=[*_plum_puzzles(), second]) as w:
        w.gdb.groups_of_file.return_value = [
            make_round(id=7, name="Plum", target_puzzle_id=100),
            make_round(id=8, name="Big Top", target_puzzle_id=200)]
        w.by_id(100).solved, second.solved = True, both_solved
        w.files.group_files.return_value = [{"spreadsheet_id": PLUM, "in_solved_folder": recorded}]
        report = ReconcileReport()
        await w.svc._reconcile_group_file_folders(
            w.hunt, {"found": {PLUM: ("Plum and Big Top", folder)}}, report, apply=apply)

        assert [a.kind for a in report.actions] == (["file_move"] if moves_to else [])
        if apply and moves_to:
            w.cog.move_file.assert_awaited_once_with(PLUM, moves_to, folder)
        else:
            w.cog.move_file.assert_not_awaited()
        if apply:       # the record is put right as well
            w.files.set_in_solved_folder.assert_called_once_with(10, PLUM, both_solved)
        else:
            w.files.set_in_solved_folder.assert_not_called()


@pytest.mark.asyncio
async def test_reconcile_does_not_record_a_folder_move_that_failed():
    from bot.core.reconcile import ReconcileReport
    with _World() as w:
        w.gdb.groups_of_file.return_value = [make_round(id=7, target_puzzle_id=100)]
        w.by_id(100).solved = True
        w.files.group_files.return_value = [{"spreadsheet_id": PLUM, "in_solved_folder": 0}]
        w.cog.move_file.side_effect = RuntimeError("Drive 500")
        report = ReconcileReport()
        await w.svc._reconcile_group_file_folders(
            w.hunt, {"found": {PLUM: ("Plum Meta", "FOLDER")}}, report, apply=True)
        assert len(report.failures) == 1
        w.files.set_in_solved_folder.assert_not_called()


# --- what the dashboard is told -------------------------------------------------

def test_the_drawer_line_says_which_kind_of_file_and_every_group_sharing_it():
    from bot.web import data
    puzzles = [
        {"id": 1, "sheet_file": data.sheet_file_payload(
            {"google_sheet_id": "SHARED", "google_page_id": "11"})},
        {"id": 2, "sheet_file": data.sheet_file_payload(
            {"google_sheet_id": "OWN2", "google_page_id": "21"})},
        {"id": 3, "sheet_file": data.sheet_file_payload(
            {"google_sheet_id": "", "google_page_id": "31"})},
        {"id": 4, "sheet_file": data.sheet_file_payload(
            {"google_sheet_id": "", "google_page_id": ""})},
    ]
    groups = [{"id": 7, "name": "Sideshow Alley", "file_id": "SHARED"},
              {"id": 8, "name": "Big Top", "file_id": "SHARED"},
              {"id": 9, "name": "No file", "file_id": ""}]

    data.attach_group_files(puzzles, groups)

    assert puzzles[0]["sheet_file"] == {
        "kind": "group", "file_id": "SHARED",
        "groups": [{"id": 7, "name": "Sideshow Alley"}, {"id": 8, "name": "Big Top"}]}
    assert puzzles[1]["sheet_file"] == {"kind": "own", "file_id": "OWN2", "groups": []}
    assert puzzles[2]["sheet_file"] == {"kind": "hunt", "file_id": "", "groups": []}
    assert puzzles[3]["sheet_file"] is None


def test_a_board_group_carries_its_file_and_every_group_in_it():
    from bot.web import data
    all_groups = [
        {"id": 7, "name": "Sideshow Alley", "group_code": "AAAAAA", "type": "Metapuzzle",
         "target_puzzle_id": 100, "file_id": "SHARED", "file_url": "URL", "page_url": "PAGE",
         "file_edit_at": "2026-12-25T10:00:00+00:00",
         "file_groups": ["Sideshow Alley", "Big Top"]},
        {"id": 9, "name": "No file", "group_code": "BBBBBB", "type": "Metapuzzle",
         "target_puzzle_id": 0, "file_id": "", "file_url": None, "file_edit_at": None,
         "file_groups": []},
    ]
    board = {g["tag_group_id"]: g for g in data.build_board([], {}, all_groups)}

    assert (board[7]["file_url"], board[7]["file_edit_at"], board[7]["file_groups"]) == (
        "URL", "2026-12-25T10:00:00+00:00", ["Sideshow Alley", "Big Top"])
    assert (board[9]["file_url"], board[9]["file_edit_at"], board[9]["file_groups"]) == (
        None, None, [])
    assert (board[7]["page_url"], board[9]["page_url"]) == ("PAGE", None)


@pytest.mark.asyncio
async def test_a_note_that_is_the_last_tab_of_a_file_is_left_there():
    """A spreadsheet cannot be emptied: the note in a group's file every tab has
    left is not deleted (and the delete is not retried twelve times)."""
    from bot.core.puzzle_service import PuzzleService
    cog = MagicMock()
    cog.delete_sheet_tab = AsyncMock()
    cog.sheet_list = AsyncMock(return_value={"sheets": [_sheet(500, "Moved: Hall", 0)]})
    await PuzzleService._remove_stub_tab(cog, PLUM, "500")
    cog.delete_sheet_tab.assert_not_awaited()

    cog.sheet_list.return_value = {"sheets": [_sheet(100, "Plum Meta", 0),
                                              _sheet(500, "Moved: Hall", 1)]}
    await PuzzleService._remove_stub_tab(cog, PLUM, "500")
    cog.delete_sheet_tab.assert_awaited_once_with("500", PLUM)


@pytest.mark.asyncio
async def test_unsolving_the_first_solved_puzzle_moves_nothing():
    """Review 2026-12-25. Hall was solved before Done, so its block already sits
    just before Done's tabs. Moving a tab to an index on its right lands one
    short: Hall's subpuzzles ended up after Done."""
    with _World() as w:
        hall = w.by_id(1)
        hall.solved = True
        w.cog.sheet_list.return_value = {"sheets": [
            _sheet(100, "Plum Meta", 0), _sheet(41, "Kid", 1), _sheet(11, "Hall", 2),
            _sheet(12, "Hall notes", 3), _sheet(21, "Left", 4), _sheet(31, "Right", 5),
            _sheet(51, "Done", 6), _sheet(52, "Done notes", 7)]}

        await w.svc._unsolve_in_group_file(w.cog, w.hunt, hall)

        w.cog.restore_puzzle_from_solved_sheet.assert_awaited_once_with(
            hall, restore_index=None, hunt=w.hunt)
        w.cog.move_tabs_to_index.assert_not_awaited()


def test_a_groups_file_no_group_names_is_still_shown_as_a_shared_file():
    """Its group was deleted in a hunt that leaves the tabs where they are: the
    drawer must not say "a file of its own", and it offers the way out."""
    from bot.web import data
    row = {"google_sheet_id": "ORPHAN", "google_page_id": "11", "in_group_file": 1}
    assert data.sheet_file_payload(row) == {"kind": "group", "file_id": "ORPHAN", "groups": []}
    assert data.sheet_file_payload({**row, "in_group_file": 0})["kind"] == "own"


# --- targets at the far left of a shared file (user, 2026-12-25) ----------------

@pytest.mark.asyncio
async def test_the_target_place_is_just_after_the_last_unsolved_targets_tabs():
    with _World() as w:
        # Plum Meta (100) is the only target, at index 0.
        assert await w.svc._group_file_target_index(w.cog, w.hunt, PLUM) == 1
        assert await w.svc._group_file_target_index(w.cog, w.hunt, PLUM, exclude_id=100) == 0
        # Hall becomes a target too: its block (11, 12, 21, 31) is at 1 to 4.
        w.by_id(1).is_target = True
        assert await w.svc._group_file_target_index(w.cog, w.hunt, PLUM) == 5
        # A SOLVED target's tabs are at the end with the solved ones: not counted.
        w.by_id(5).is_target = True
        assert await w.svc._group_file_target_index(w.cog, w.hunt, PLUM) == 5


@pytest.mark.asyncio
async def test_a_puzzle_promoted_among_the_others_moves_to_the_targets_side():
    """Kid (tab 41, index 5) becomes Big Top's target in Plum's file: its tab
    goes to index 1, just after Plum Meta. Same spreadsheet, same link."""
    with _World() as w:
        kid = w.by_id(4)
        kid.is_target = True
        big_top = make_round(id=8, name="Big Top", target_puzzle_id=4)
        big_top.google_sheet_id = PLUM

        await w.svc._targets_to_the_left(w.hunt, big_top)

        w.cog.move_tabs_to_index.assert_awaited_once_with(PLUM, ["41"], 1)


@pytest.mark.asyncio
async def test_a_promoted_puzzle_takes_its_extras_and_subpuzzles_with_it():
    with _World() as w:
        w.cog.sheet_list.return_value = {"sheets": [
            _sheet(100, "Plum Meta", 0), _sheet(41, "Kid", 1), _sheet(11, "Hall", 2),
            _sheet(12, "Hall notes", 3), _sheet(21, "Left", 4), _sheet(31, "Right", 5)]}
        hall = w.by_id(1)
        hall.is_target = True
        group = make_round(id=8, target_puzzle_id=1)
        group.google_sheet_id = PLUM

        await w.svc._targets_to_the_left(w.hunt, group)

        w.cog.move_tabs_to_index.assert_awaited_once_with(PLUM, ["11", "12", "21", "31"], 1)


@pytest.mark.asyncio
async def test_a_target_already_on_the_left_or_not_in_a_group_file_is_not_moved():
    with _World() as w:
        plum = make_round(id=7, target_puzzle_id=100)
        plum.google_sheet_id = PLUM
        await w.svc._targets_to_the_left(w.hunt, plum)            # Plum Meta, index 0

        tab = make_puzzle(id=60, is_target=True)                  # a tab of the hunt's spreadsheet
        tab.google_sheet_id, tab.google_page_id = "", "600"
        w.puzzles.append(tab)
        await w.svc._targets_to_the_left(w.hunt, make_round(id=9, target_puzzle_id=60))

        solved = w.by_id(5)                                       # solved: it stays at the end
        solved.is_target = True
        await w.svc._targets_to_the_left(w.hunt, make_round(id=10, target_puzzle_id=5))

        w.cog.move_tabs_to_index.assert_not_awaited()


@pytest.mark.asyncio
async def test_unsolving_a_target_brings_it_back_to_the_targets_side_not_before_the_solved():
    with _World() as w:
        kid = w.by_id(4)
        kid.is_target, kid.solved = True, True
        w.cog.sheet_list.return_value = {"sheets": [
            _sheet(100, "Plum Meta", 0), _sheet(11, "Hall", 1), _sheet(12, "Hall notes", 2),
            _sheet(21, "Left", 3), _sheet(31, "Right", 4), _sheet(51, "Done", 5),
            _sheet(52, "Done notes", 6), _sheet(41, "Kid", 7)]}

        await w.svc._unsolve_in_group_file(w.cog, w.hunt, kid)

        # After Plum Meta (index 1), not before Done (index 5).
        w.cog.restore_puzzle_from_solved_sheet.assert_awaited_once_with(
            kid, restore_index=1, hunt=w.hunt)


# --- reconcile reports what the sheet-move worker has not managed ---------------

def test_reconcile_reports_overdue_sheet_moves_and_only_reports_them():
    import datetime

    from bot.core.puzzle_service import PuzzleService
    from bot.core.reconcile import ReconcileReport
    now = datetime.datetime(2026, 12, 25, 12, 0, tzinfo=datetime.timezone.utc)
    hunt = _files_hunt()
    kid, hall = make_puzzle(id=4, name="Kid"), make_puzzle(id=1, name="Hall")
    report = ReconcileReport()
    with patch(f"{SERVICE}.SheetMovesDb") as moves:
        moves.overdue_in_hunt.return_value = [
            {"id": 1, "puzzle_id": 4, "kind": "solve", "attempts": 3},
            {"id": 2, "puzzle_id": 1, "kind": "stub", "attempts": 1},
            {"id": 3, "puzzle_id": None, "kind": "stub", "attempts": 0}]
        PuzzleService._report_overdue_sheet_moves(hunt, [kid, hall], report, now=now)

        # Ten minutes' grace: the worker ticks once a minute.
        moves.overdue_in_hunt.assert_called_once_with(10, now - datetime.timedelta(minutes=10))
        assert not [c for c in moves.mock_calls if c[0] != "overdue_in_hunt"]   # nothing written
    assert report.failures == [
        ("sheet move (Kid)",
         "its solved tab has not moved to the solved spreadsheet (3 failed tries); the bot keeps trying"),
        ("sheet move (Hall)",
         "its old place has not been cleared (1 failed try); the bot keeps trying"),
        ("sheet move (a deleted puzzle)",
         "its old place has not been cleared (0 failed tries); the bot keeps trying")]
    assert report.actions == []


def test_a_reconcile_that_cannot_read_the_moves_still_finishes():
    from bot.core.puzzle_service import PuzzleService
    from bot.core.reconcile import ReconcileReport
    report = ReconcileReport()
    with patch(f"{SERVICE}.SheetMovesDb") as moves:
        moves.overdue_in_hunt.side_effect = RuntimeError("db down")
        PuzzleService._report_overdue_sheet_moves(_files_hunt(), [], report)
    assert report.failures == []


# --- the file's name (user, 2027-01-01): after its groups, never the target ------

@pytest.mark.parametrize("names,kind,title", [
    ([], None, None),
    (["Plum"], None, "Plum"),
    (["Plum"], "meta", "Plum's Meta Sheet"),
    (["Plum"], "metameta", "Plum's Metameta Sheet"),
    (["Plum"], "capstone", "Plum's Capstone Sheet"),
    (["Plum"], "runaround", "Plum's Runaround Sheet"),
    (["Plum", "Big Top"], None, "Plum and Big Top"),
    (["Plum", "Big Top", "Olive"], None, "Plum, Big Top and 1 more"),
    (["Plum", "Big Top", "Olive", "Fig"], None, "Plum, Big Top and 2 more"),
])
def test_group_file_title(names, kind, title):
    assert loc.group_file_title(names, kind) == title


@pytest.mark.parametrize("target,type_,title", [
    ("Plum", "Round", "Plum's Meta Sheet"),
    (" plum ", "Round", "Plum's Meta Sheet"),         # the same name: case and spacing do not count
    ("Plum", "Capstone", "Plum's Capstone Sheet"),
    ("Plum", "Runaround", "Plum's Runaround Sheet"),
    ("Plum Meta", "Round", "Plum"),
    (None, "Group", "Plum"),
])
def test_a_file_is_named_after_its_group_and_says_the_kind_only_when_the_target_has_the_same_name(
        target, type_, title):
    puzzles = [make_puzzle(id=100, name=target, is_target=True)] if target else []
    with _World(puzzles=puzzles) as w:
        w.pdb.get_all_from_tag_group.return_value = puzzles
        group = make_round(id=7, name="Plum", target_puzzle_id=100 if target else 0)
        group.type = type_
        w.gdb.groups_of_file.return_value = [group]
        assert w.svc._group_file_title(w.hunt, PLUM) == title


def _named(w, *groups):
    w.cog.rename_file = AsyncMock()
    w.gdb.groups_of_file.return_value = list(groups)


@pytest.mark.asyncio
async def test_a_group_joining_a_file_adds_its_name():
    plum, big_top = make_round(id=7, name="Plum"), make_round(id=8, name="Big Top", target_puzzle_id=200)
    with _World(puzzles=[_in_plum(200, "Big Top Meta", 200, is_target=True)]) as w:
        w.files.kind_of.return_value, w.files.row_of.return_value = "group", _row(False)
        _named(w, plum, big_top)
        await w.svc.ensure_group_file(w.hunt, big_top)
        w.cog.rename_file.assert_awaited_once_with(PLUM, "Plum and Big Top")


@pytest.mark.asyncio
async def test_renaming_a_group_renames_its_file_and_a_drive_failure_does_not_undo_it():
    plum = make_round(id=7, name="Plum")
    plum.google_sheet_id = PLUM
    with _World() as w:
        _named(w, plum)
        w.cog.rename_file.side_effect = RuntimeError("Drive 500")
        w.svc.notifier = MagicMock(refresh_group_info=AsyncMock(), refresh_info=AsyncMock(),
                                   board_changed=AsyncMock())
        await w.svc.rename_group(None, w.hunt, plum, "Damson")
        w.cog.rename_file.assert_awaited_once_with(PLUM, "Damson")
        w.gdb.commit.assert_called_once_with(plum)


@pytest.mark.asyncio
async def test_renaming_a_group_with_no_file_renames_nothing():
    with _World() as w:
        _named(w)
        w.svc.notifier = MagicMock(refresh_group_info=AsyncMock(), refresh_info=AsyncMock(),
                                   board_changed=AsyncMock())
        await w.svc.rename_group(None, w.hunt, make_round(id=7, name="Plum"), "Damson")
        w.cog.rename_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_deleted_group_leaves_the_files_name():
    with _World() as w:
        _named(w, make_round(id=8, name="Big Top"))
        w.files.row_of.return_value = {**_row(False), "forming_group_id": 7}
        assert await w.svc.retire_group_file(w.hunt, PLUM) == "kept"
        w.cog.rename_file.assert_awaited_once_with(PLUM, "Big Top")


@pytest.mark.asyncio
async def test_a_file_that_is_one_puzzles_again_takes_the_puzzles_name():
    kid = _in_plum(4, "Kid", 41)
    with _World(puzzles=[kid]) as w, patch(f"{SERVICE}._sync_sheet_files"):
        _named(w)
        w.pdb.get_by_attr.side_effect = lambda **kw: kid
        assert await w.svc.retire_group_file(w.hunt, PLUM) == "own_again"
        w.cog.rename_file.assert_awaited_once_with(PLUM, "Kid")


@pytest.mark.asyncio
async def test_taking_back_a_targets_file_gives_it_the_targets_name():
    target = _own_target()
    plum = make_round(id=7, name="Plum", target_puzzle_id=100)
    plum.google_sheet_id = "OWN100"
    with _World(puzzles=[target]) as w, patch(f"{SERVICE}._sync_sheet_files"):
        _named(w, plum)
        assert await w.svc.undo_group_file(w.hunt, plum) is True
        w.cog.rename_file.assert_awaited_once_with("OWN100", "Plum Meta")


@pytest.mark.asyncio
async def test_a_fold_names_both_files_after_the_groups_now_in_them():
    """Spies leaves PLUM (Olive is still there) for BIG, where Big Top is."""
    target = _in_plum(200, "Spies Meta", 200, is_target=True)
    target.google_sheet_id = "BIG"
    spies = make_round(id=8, name="Spies", target_puzzle_id=200)
    spies.google_sheet_id = PLUM
    big_top = make_round(id=9, name="Big Top")
    big_top.google_sheet_id = "BIG"
    with _World(puzzles=[target]) as w:
        _named(w)
        w.files.row_of.return_value = {**_row(False), "forming_group_id": 8}
        w.gdb.groups_of_file.side_effect = lambda _hunt, file: {
            PLUM: [make_round(id=6, name="Olive")], "BIG": [spies, big_top]}[file]
        await w.svc.settle_folded_group_file(w.hunt, spies, big_top)
        assert sorted(c.args for c in w.cog.rename_file.await_args_list) == [
            ("BIG", "Spies and Big Top"), (PLUM, "Olive")]


@pytest.mark.asyncio
@pytest.mark.parametrize("apply", [False, True])
async def test_reconcile_names_a_group_file_after_its_groups(apply):
    from bot.core.reconcile import ReconcileReport
    with _World() as w:
        names = {PLUM: "Plum", "RIGHT": "Olive"}
        _named(w)
        w.gdb.groups_of_file.side_effect = lambda _hunt, file: (
            [make_round(id=7, name=names[file], target_puzzle_id=100)] if file in names else [])
        w.files.group_files.return_value = [
            {"spreadsheet_id": i, "in_solved_folder": 0} for i in (PLUM, "RIGHT", "NOBODYS")]
        report = ReconcileReport()
        await w.svc._reconcile_group_file_folders(w.hunt, {"found": {
            PLUM: ("Plum Meta", "FOLDER"), "RIGHT": ("Olive", "FOLDER"),
            "NOBODYS": ("Old", "FOLDER")}}, report, apply=apply)
        assert [(a.kind, a.target, a.detail) for a in report.actions] == [
            ("file_rename", "Plum", 'file is named "Plum Meta"')]
        if apply:
            w.cog.rename_file.assert_awaited_once_with(PLUM, "Plum")
        else:
            w.cog.rename_file.assert_not_awaited()


def _hunt_files(w, **names):
    """Drive holds *names* ({file: name}); each file is one plain group's, of that
    id's name. Returns the groups, by file, for a test to rename."""
    groups = {f: make_round(id=n, name=f, target_puzzle_id=0) for n, f in enumerate(names, 1)}
    w.files.group_files.return_value = [{"spreadsheet_id": f} for f in names]
    w.gdb.groups_of_file.side_effect = lambda _hunt, f: [groups[f]]
    w.cog.rename_file = AsyncMock()
    w.cog.list_folder = AsyncMock(side_effect=lambda folder: [
        {"id": f, "name": n} for f, n in names.items()] if folder == "FOLDER" else [])
    return groups


@pytest.mark.asyncio
async def test_after_a_change_only_a_file_whose_name_is_wrong_is_renamed_and_drive_is_read_once():
    with _World() as w:
        groups = _hunt_files(w, Plum="Plum", Olive="Old name")
        await w.svc._settle_group_file_names(w.hunt)
        w.cog.rename_file.assert_awaited_once_with("Olive", "Olive")
        await w.svc._settle_group_file_names(w.hunt)           # nothing changed: no call at all
        assert (w.cog.rename_file.await_count, w.cog.list_folder.await_count) == (1, 2)
        groups["Plum"].name = "Damson"
        await w.svc._settle_group_file_names(w.hunt)
        assert w.cog.rename_file.await_args == call("Plum", "Damson")
        assert (w.cog.rename_file.await_count, w.cog.list_folder.await_count) == (2, 2)


@pytest.mark.asyncio
async def test_a_rename_that_failed_is_tried_again_after_the_next_change():
    with _World() as w:
        _hunt_files(w, Plum="Old", Olive="Older")
        w.cog.rename_file.side_effect = [RuntimeError("Drive 500"), None, None]
        await w.svc._settle_group_file_names(w.hunt)           # never raises, and goes on to Olive
        await w.svc._settle_group_file_names(w.hunt)
        assert [c.args[0] for c in w.cog.rename_file.await_args_list] == ["Plum", "Olive", "Plum"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_the_names_are_settled_with_the_matching_tab_even_when_that_fails(fails):
    with _World() as w, patch(f"{SERVICE}.HuntJsonDb"):
        w.svc.refresh_matching_tab = AsyncMock(
            side_effect=RuntimeError("Sheets 500") if fails else None, return_value=[])
        w.svc._settle_group_file_names = AsyncMock()
        await w.svc.refresh_matching_tab_safe(w.hunt)
        w.svc._settle_group_file_names.assert_awaited_once()
