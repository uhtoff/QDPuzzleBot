"""The `groups` defaults (sheet engine stage 5): what a hunt in `groups` mode
does by itself, and that no other hunt does it.

13 December rules: a group gets its file when it gains its target (1); a
puzzle's sheet follows its channel into its target's file, once (3); a target
that later feeds another stays put (4); the sheet goes back to a file of its own
when its last feed tag goes (9) or its group is deleted (8).

The automatic moves are SCHEDULED: these tests patch bot.core.sheet_ops' runs
on the service module and read what was scheduled.
"""
import asyncio
import copy
import datetime
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from googleapiclient.errors import HttpError

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core import sheet_location as loc
from bot.core import sheet_ops
from bot.core.errors import OldTargetNotDeleted
from tests.conftest import make_hunt, make_puzzle, make_round

SERVICE = "bot.core.puzzle_service"
PLUM = "PLUMFILE"


def _hunt(mode="groups", shared=False):
    """*shared*: ungrouped puzzles are tabs in the hunt's spreadsheet (the
    hunt's default). Off here unless a test is about it, so that "back to a
    file of its own" reads as written."""
    return make_hunt(sheet_mode=mode, solved_sheet_id="", drive_folder_id="FOLDER",
                     solved_folder_id="SOLVEDFOLDER", shared_unassigned_sheet=shared)


def _service(hunt=None):
    from bot.core.puzzle_service import PuzzleService
    svc = PuzzleService(MagicMock())
    svc.move_block = AsyncMock(return_value={"ok": True, "url": "U", "moved": [1]})
    svc.refresh_targets = AsyncMock(return_value=[])
    svc._refresh_header_if_fed_changed = AsyncMock()
    return svc


def _puzzle(id=1, file="OWN1", shared=False, **kw):
    p = make_puzzle(id=id, **kw)
    p.google_sheet_id, p.google_page_id, p.shared_file = file, str(id * 10), shared
    p.on_solved_sheet = False
    return p


def _plum(file=PLUM):
    plum = make_round(id=7, name="Plum", target_puzzle_id=100)
    plum.google_sheet_id = file
    return plum


@pytest.fixture(autouse=True)
def _no_groups_name_any_file(monkeypatch):
    """The return rule asks which groups name the puzzle's file. Unless a test
    says otherwise, none does (and the question never reaches the database)."""
    import bot.core.puzzle_service as service
    monkeypatch.setattr(service.TagGroupJsonDb, "groups_of_file", MagicMock(return_value=[]))


async def _settle():
    """Let scheduled tasks run."""
    for _ in range(3):
        await asyncio.sleep(0)


# --- the mode and its two questions ---------------------------------------------

def test_the_three_modes_and_what_each_decides():
    assert loc.SHEET_MODES == ("tabs", "files", "groups")
    table = {mode: (loc.new_sheets_get_own_file(_hunt(mode)), loc.groups_get_files(_hunt(mode)),
                    loc.mode_uses_folder(mode)) for mode in loc.SHEET_MODES}
    assert table == {"tabs": (False, False, False),
                     "files": (True, False, True),
                     "groups": (True, True, True)}
    assert loc.groups_get_files(None) is False


def test_a_solved_spreadsheet_can_only_be_turned_on_in_a_tabs_hunt():
    svc = _service()
    for mode in ("files", "groups"):
        with pytest.raises(RuntimeError, match="files_mode_no_solved_sheet"):
            asyncio.run(svc.create_hunt_solved_sheet(_hunt(mode)))


# --- rule 1: a group gets its file when it gains its target ---------------------

@pytest.mark.asyncio
async def test_a_group_gets_its_file_when_it_gains_its_target_in_a_groups_hunt_only():
    svc = _service()
    svc.ensure_group_file = AsyncMock(return_value={"ok": True})
    plum = _plum(file="")

    await svc._group_gained_target(_hunt("files"), plum)
    await svc._group_gained_target(_hunt("tabs"), plum)
    svc.ensure_group_file.assert_not_awaited()

    hunt = _hunt("groups")
    await svc._group_gained_target(hunt, plum)
    svc.ensure_group_file.assert_awaited_once_with(hunt, plum)


@pytest.mark.asyncio
async def test_a_file_that_cannot_be_given_does_not_fail_the_group():
    svc = _service()
    svc.ensure_group_file = AsyncMock(side_effect=RuntimeError("db down"))
    await svc._group_gained_target(_hunt(), _plum(file=""))      # logged, not raised


def test_every_place_a_group_gains_its_target_gives_it_its_file():
    """Four places set a group's target; each must be followed by the hook, or a
    group formed that way in a groups hunt has no file and its new puzzles get
    files of their own."""
    import inspect

    from bot.core.puzzle_service import PuzzleService
    source = inspect.getsource(PuzzleService)
    sets = source.count("target_puzzle_id = puzzle.id")
    assert sets == 4
    assert source.count("await self._group_gained_target(") == sets


# --- rule 3: the sheet follows the channel --------------------------------------

@pytest.mark.asyncio
async def test_a_move_tag_schedules_the_sheet_to_follow_in_a_groups_hunt():
    svc, hunt, hall, plum = _service(), _hunt(), _puzzle(), _plum()
    follow = AsyncMock(return_value={"ok": True})
    with patch(f"{SERVICE}.HuntJsonDb") as hdb, \
            patch.object(sheet_ops, "follow_channel", follow):
        hdb.get_by_attr.return_value = hunt
        svc._schedule_sheet_follow(hall, plum)
        await _settle()
    follow.assert_awaited_once_with(svc, hunt, 1, 7)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["files", "tabs"])
async def test_a_files_hunt_schedules_nothing(mode):
    svc, hunt, plum = _service(), _hunt(mode), _plum()
    in_file = _puzzle(id=2, file=PLUM, shared=True)
    follow, back = AsyncMock(), AsyncMock()
    with patch(f"{SERVICE}.HuntJsonDb") as hdb, \
            patch.object(sheet_ops, "follow_channel", follow), \
            patch.object(sheet_ops, "return_to_ungrouped", back):
        hdb.get_by_attr.return_value = hunt
        svc._schedule_sheet_follow(_puzzle(), plum)
        svc._schedule_sheet_return(hunt, in_file)
        await _settle()
    follow.assert_not_awaited()
    back.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda p, g: setattr(p, "is_target", True),            # rule 4: a target stays put
    lambda p, g: setattr(p, "mini_of", 9),                 # it moves with its parent
    lambda p, g: setattr(p, "sheet_moved_once", True),     # once only
    lambda p, g: setattr(p, "shared_file", True),          # already in a group's file
    lambda p, g: setattr(g, "target_puzzle_id", 0),        # a group with no target has no file
])
async def test_no_follow_is_scheduled_for(change):
    svc, hunt, hall, plum = _service(), _hunt(), _puzzle(), _plum()
    change(hall, plum)
    follow = AsyncMock()
    with patch(f"{SERVICE}.HuntJsonDb") as hdb, \
            patch.object(sheet_ops, "follow_channel", follow):
        hdb.get_by_attr.return_value = hunt
        svc._schedule_sheet_follow(hall, plum)
        await _settle()
    follow.assert_not_awaited()


def _tagging_world(svc, hunt):
    """Patches for tag_with_edge: the stores it touches, and no placements."""
    return [patch(f"{SERVICE}.HuntJsonDb"), patch(f"{SERVICE}.PuzzleJsonDb"),
            patch(f"{SERVICE}.TagGroupJsonDb"), patch(f"{SERVICE}.place_on_join"),
            patch(f"{SERVICE}.is_multi_answer", return_value=False)]


async def _tag(svc, hunt, puzzle, group, eligible=(), **kw):
    svc._eligible = MagicMock(return_value=list(eligible))
    svc._schedule_sheet_follow = MagicMock()
    patchers = _tagging_world(svc, hunt)
    started = [p.start() for p in patchers]
    try:
        started[0].get_by_attr.return_value = hunt
        await svc.tag_with_edge(puzzle, group, "feeds", **kw)
    finally:
        for p in patchers:
            p.stop()
    return svc._schedule_sheet_follow


@pytest.mark.asyncio
async def test_a_first_feed_tag_that_moves_the_channel_takes_the_sheet_too():
    svc, hunt, hall, plum = _service(), _hunt(), _puzzle(), _plum()
    scheduled = await _tag(svc, hunt, hall, plum, move_channel=True)
    scheduled.assert_called_once_with(hall, plum)


@pytest.mark.asyncio
async def test_an_add_only_tag_schedules_no_move():
    """An add tags the puzzle and leaves its channel where it is: so its sheet too."""
    svc, hunt, hall, plum = _service(), _hunt(), _puzzle(), _plum()
    scheduled = await _tag(svc, hunt, hall, plum)                # move_channel False
    scheduled.assert_not_called()


@pytest.mark.asyncio
async def test_a_later_feed_tag_moves_no_sheet():
    """It already feeds another target: this is not its first, so nothing follows."""
    svc, hunt, hall, plum = _service(), _hunt(), _puzzle(), _plum()
    scheduled = await _tag(svc, hunt, hall, plum, eligible=[55], move_channel=True)
    scheduled.assert_not_called()


@pytest.mark.asyncio
async def test_the_move_kind_of_tag_schedules_the_follow():
    svc, hall, plum = _service(), _puzzle(), _plum()
    svc.tag_with_edge = AsyncMock()
    svc._schedule_sheet_follow = MagicMock()
    hall.tags = []
    await svc._tag_edge_only(hall, plum, "feeds", None, None)
    svc._schedule_sheet_follow.assert_called_once_with(hall, plum)

    svc._schedule_sheet_follow.reset_mock()
    await svc._tag_edge_only(hall, plum, "informs", None, None)    # informs moves nothing
    svc._schedule_sheet_follow.assert_not_called()


# --- the move itself, decided under the locks -----------------------------------

@pytest.mark.asyncio
async def test_follow_first_feed_moves_it_into_the_groups_file():
    svc, hunt, plum = _service(), _hunt(), _plum()
    hall = _puzzle()
    hall.add_edge(7, "feeds")
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        result = await svc.follow_first_feed(hunt, hall, plum)
    assert result["ok"] is True
    svc.move_block.assert_awaited_once_with(hunt, hall, "group", PLUM, now=None)
    pdb.mark_sheet_moved_once.assert_called_once_with(1)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda p: setattr(p, "sheet_moved_once", True),
    lambda p: setattr(p, "shared_file", True),
    lambda p: setattr(p, "is_target", True),
    lambda p: p.remove_edge(7, "feeds"),               # untagged again before the move ran
])
async def test_follow_first_feed_does_nothing_when_it_is_no_longer_needed(change):
    svc, hunt, plum = _service(), _hunt(), _plum()
    hall = _puzzle()
    hall.add_edge(7, "feeds")
    change(hall)
    assert await svc.follow_first_feed(hunt, hall, plum) == {"ok": False, "reason": "not_needed"}
    svc.move_block.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_second_follow_finds_it_moved_and_does_nothing():
    """Two feeds tags land before the first move does: it moves once. The first
    run sets the flag under the locks; the second reads it."""
    svc, hunt, plum = _service(), _hunt(), _plum()
    hall = _puzzle()
    hall.add_edge(7, "feeds")
    svc.notifier = MagicMock(board_changed=AsyncMock())
    svc.after_block_move = AsyncMock()
    with patch(f"{SERVICE}.PuzzleJsonDb"), \
            patch("bot.core.sheet_ops.PuzzleJsonDb") as ops_pdb, \
            patch("bot.core.sheet_ops.TagGroupJsonDb") as ops_gdb, \
            patch("bot.core.sheet_ops.with_minis_lock_ids", side_effect=lambda pid: {pid}):
        ops_pdb.get_by_attr.return_value = hall
        ops_gdb.get_by_attr.return_value = plum
        first, second = await asyncio.gather(
            sheet_ops.follow_channel(svc, hunt, 1, 7),
            sheet_ops.follow_channel(svc, hunt, 1, 7))

    assert sorted([first["ok"], second["ok"]]) == [False, True]
    svc.move_block.assert_awaited_once()
    svc.after_block_move.assert_awaited_once()


# --- rule 9: the last feed tag goes ---------------------------------------------

@pytest.mark.asyncio
async def test_losing_the_last_feed_tag_schedules_the_return():
    svc, hunt = _service(), _hunt()
    hall = _puzzle(file=PLUM, shared=True)
    back = AsyncMock(return_value={"ok": True})
    with patch.object(sheet_ops, "return_to_ungrouped", back):
        svc._schedule_sheet_return(hunt, hall)
        await _settle()
    back.assert_awaited_once_with(svc, hunt, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda p: p.add_edge(8, "feeds"),                   # it still feeds another target
    lambda p: setattr(p, "shared_file", False),         # already in a file of its own
    lambda p: setattr(p, "is_target", True),
    lambda p: setattr(p, "mini_of", 9),
])
async def test_no_return_is_scheduled_for(change):
    svc, hunt = _service(), _hunt()
    hall = _puzzle(file=PLUM, shared=True)
    change(hall)
    back = AsyncMock()
    with patch.object(sheet_ops, "return_to_ungrouped", back):
        svc._schedule_sheet_return(hunt, hall)
        await _settle()
    back.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_informs_tag_left_behind_does_not_keep_it_in_the_file():
    svc, hunt = _service(), _hunt()
    hall = _puzzle(file=PLUM, shared=True)
    hall.add_edge(7, "informs")
    back = AsyncMock(return_value={"ok": True})
    with patch.object(sheet_ops, "return_to_ungrouped", back):
        svc._schedule_sheet_return(hunt, hall)
        await _settle()
    back.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_return_gives_it_a_file_of_its_own_and_lets_it_move_again():
    svc, hunt = _service(), _hunt()
    hall = _puzzle(file=PLUM, shared=True)
    hall.sheet_moved_once = True
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        result = await svc.return_sheet_to_ungrouped(hunt, hall)
    assert result["ok"] is True
    svc.move_block.assert_awaited_once_with(hunt, hall, "own", now=None)
    pdb.mark_sheet_moved_once.assert_called_once_with(1, False)
    assert hall.sheet_moved_once is False


@pytest.mark.asyncio
async def test_a_solved_puzzle_is_not_sent_back():
    """move_block refuses a solved puzzle out of a group's file: it stays, and
    keeps its flag."""
    svc, hunt = _service(), _hunt()
    svc.move_block.return_value = {"ok": False, "reason": "solved"}
    done = _puzzle(file=PLUM, shared=True, solved=True)
    done.sheet_moved_once = True
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        assert await svc.return_sheet_to_ungrouped(hunt, done) == {
            "ok": False, "reason": "solved"}
        pdb.mark_sheet_moved_once.assert_not_called()
    assert done.sheet_moved_once is True


@pytest.mark.asyncio
async def test_the_return_does_nothing_once_it_feeds_something_again():
    svc, hunt = _service(), _hunt()
    hall = _puzzle(file=PLUM, shared=True)
    hall.add_edge(8, "feeds")
    assert await svc.return_sheet_to_ungrouped(hunt, hall) == {
        "ok": False, "reason": "not_needed"}
    svc.move_block.assert_not_awaited()


# --- rule 8: deleting a group ---------------------------------------------------

@pytest.mark.asyncio
async def test_after_a_group_is_deleted_each_kept_puzzle_returns_then_the_file_is_retired():
    svc, hunt = MagicMock(), _hunt()
    order = []

    async def back(service, h, pid):
        order.append(("return", pid))
        return {"ok": pid != 2, "reason": "not_needed"}

    async def retire(h, file_id):
        order.append(("retire", file_id))
        return "with_notes"
    svc.retire_group_file = AsyncMock(side_effect=retire)
    svc.notifier.board_changed = AsyncMock()
    with patch.object(sheet_ops, "return_to_ungrouped", back):
        result = await sheet_ops.after_group_deleted(svc, hunt, PLUM, [1, 2, 3])

    assert order == [("return", 1), ("return", 2), ("return", 3), ("retire", PLUM)]
    assert result == {"moved": [1, 3], "file": "with_notes"}


def _retire_world():
    return (patch(f"{SERVICE}.TagGroupJsonDb"), patch(f"{SERVICE}.PuzzleJsonDb"),
            patch(f"{SERVICE}.SheetFilesDb"), patch(f"{SERVICE}.SheetMovesDb"))


@pytest.mark.asyncio
async def test_a_shared_file_survives_one_groups_deletion():
    """Big Top still names the file: it stays, and Big Top is now the group
    that formed it."""
    svc, hunt = _service(), _hunt()
    svc._settle_group_file_folder = AsyncMock()
    svc._gsheet_cog = MagicMock()
    g, p, f, m = _retire_world()
    with g as gdb, p, f as files, m as moves:
        gdb.groups_of_file.return_value = [make_round(id=8, name="Big Top")]
        files.row_of.return_value = {"forming_group_id": 7}        # the deleted group
        assert await svc.retire_group_file(hunt, PLUM) == "kept"
        files.set_forming_group.assert_called_once_with(10, PLUM, 8)
        files.drop_group.assert_not_called()
        moves.rekind_from.assert_not_called()
    svc._gsheet_cog.return_value.delete_file.assert_not_called()
    svc._settle_group_file_folder.assert_awaited_once_with(hunt, PLUM)


@pytest.mark.asyncio
async def test_a_file_a_puzzle_is_still_in_stays():
    svc, hunt = _service(), _hunt()
    g, p, f, m = _retire_world()
    with g as gdb, p as pdb, f as files, m:
        gdb.groups_of_file.return_value = []
        pdb.get_by_attr.return_value = _puzzle(file=PLUM, shared=True)   # still feeds another
        assert await svc.retire_group_file(hunt, PLUM) == "in_use"
        files.drop_group.assert_not_called()


@pytest.mark.asyncio
async def test_an_empty_file_with_notes_standing_goes_when_their_hour_is_up():
    svc, hunt = _service(), _hunt()
    cog = MagicMock(delete_file=AsyncMock(), trash_file=AsyncMock())
    svc._gsheet_cog = MagicMock(return_value=cog)
    g, p, f, m = _retire_world()
    with g as gdb, p as pdb, f as files, m as moves:
        gdb.groups_of_file.return_value = []
        pdb.get_by_attr.return_value = None
        early, late = datetime.datetime(2026, 12, 25, 12, 10), datetime.datetime(2026, 12, 25, 13, 0)
        moves.pending_stubs_in_hunt.return_value = [
            {"id": 1, "from_sheet_id": PLUM, "due_at": early},
            {"id": 2, "from_sheet_id": PLUM, "due_at": late},
            {"id": 3, "from_sheet_id": "ELSEWHERE", "due_at": early}]
        assert await svc.retire_group_file(hunt, PLUM) == "with_notes"
        files.drop_group.assert_called_once_with(10, PLUM)
        # Review 2026-12-25: the first of these rows to come due takes the
        # whole file, so every note is made to wait for the LAST one's hour.
        assert moves.bring_forward.call_args_list == [call(1, late), call(2, late)]
        # Its notes' rows are marked as a retired file's: the worker then takes
        # the whole file, to the bin. Not "own" (review 2026-12-25): an "own"
        # row is matched on the spreadsheet alone, which sent a browser tab on
        # any other tab of this file to whichever puzzle left it last, and let
        # the file be reused as one puzzle's own.
        moves.rekind_from.assert_called_once_with(10, PLUM, "group", "retired")
    cog.delete_file.assert_not_awaited()
    cog.trash_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_empty_file_with_no_note_goes_to_the_bin_at_once():
    svc, hunt = _service(), _hunt()
    cog = MagicMock(delete_file=AsyncMock(), trash_file=AsyncMock())
    svc._gsheet_cog = MagicMock(return_value=cog)
    g, p, f, m = _retire_world()
    with g as gdb, p as pdb, f as files, m as moves, \
            patch(f"{SERVICE}.drive_sharing") as sharing:
        gdb.groups_of_file.return_value = []
        pdb.get_by_attr.return_value = None
        moves.pending_stubs_in_hunt.return_value = []
        assert await svc.retire_group_file(hunt, PLUM) == "deleted"
        files.drop_group.assert_called_once_with(10, PLUM)
        sharing.forget_file.assert_called_once_with(PLUM)
    # The bin, never a permanent delete (user, 2026-12-25): the group's notes
    # tab and tabs added by hand are in it.
    cog.trash_file.assert_awaited_once_with(PLUM)
    cog.delete_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_hunts_own_spreadsheet_is_never_retired():
    svc, hunt = _service(), _hunt()
    g, p, f, m = _retire_world()
    with g, p, f as files, m:
        assert await svc.retire_group_file(hunt, hunt.google_sheet_id) == "kept"
        files.drop_group.assert_not_called()


@pytest.mark.asyncio
async def test_a_group_deleted_with_all_its_puzzles_takes_its_file_in_one_call():
    svc, hunt, plum = _service(), _hunt(), _plum()
    cog = MagicMock(delete_file=AsyncMock(), trash_file=AsyncMock())
    svc._gsheet_cog = MagicMock(return_value=cog)
    members = [_puzzle(id=100, file=PLUM, shared=True), _puzzle(id=1, file=PLUM, shared=True)]
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files, patch(f"{SERVICE}.drive_sharing"):
        gdb.groups_of_file.return_value = [plum]
        pdb.get_all_from_hunt.return_value = [*members, _puzzle(id=9, file="OWN9")]

        assert await svc._delete_whole_group_file(hunt, plum, PLUM, {100, 1}) is True
        cog.trash_file.assert_awaited_once_with(PLUM)       # the bin (user, 2026-12-25)
        cog.delete_file.assert_not_awaited()
        files.drop_group.assert_called_once_with(10, PLUM)

        # One puzzle in the file is being kept: its tab is still there.
        cog.trash_file.reset_mock()
        assert await svc._delete_whole_group_file(hunt, plum, PLUM, {100}) is False
        # Another group names the file too.
        gdb.groups_of_file.return_value = [plum, make_round(id=8)]
        assert await svc._delete_whole_group_file(hunt, plum, PLUM, {100, 1}) is False
        cog.trash_file.assert_not_awaited()
        cog.delete_file.assert_not_awaited()


# --- the last tab of a group's file ---------------------------------------------

class _LastTabWorld:
    """Group Plum (id 7), its target Damson (100, tab 1000) in Plum's file, over
    stores and a Drive that remember what was done. As Google does, the fake
    refuses to delete a spreadsheet's last tab, and a second tab with a title
    the spreadsheet already has (whatever the capitals)."""

    def __init__(self, mode="groups", target="Damson"):
        from bot.core.puzzle_service import PuzzleService
        self.hunt = _hunt(mode)
        plum = _plum()
        plum.category_id, plum.type = 900, "Metapuzzle"
        self.damson = _puzzle(id=100, name=target, file=PLUM, shared=True, is_target=True,
                              tags=[7], channel_id=0)
        self.damson.tag_edges = {7: {"target"}}
        self.puzzles, self.groups = {100: self.damson}, {7: plum}
        self.minis = []
        self.tabs = {PLUM: {"1000": target}}        # file: {tab id: title}, in order
        self.cog = MagicMock()
        self.cog.sheet_list = AsyncMock(side_effect=self._sheet_list)
        self.cog.trash_file = AsyncMock()
        self.cog._unique_name = GoogleSheets._unique_name
        self.cog.delete_file = AsyncMock()
        self.cog.delete_sheet = AsyncMock(side_effect=self._delete_sheet)
        self.cog.delete_puzzle_spreadsheet = AsyncMock(side_effect=self._delete_puzzle_sheet)
        self.cog.create_blank_tab = AsyncMock(side_effect=self._add_tab)
        self.cog.spreadsheet_of = lambda sheet: sheet.google_sheet_id
        self.svc = svc = PuzzleService(MagicMock())
        svc._gsheet_cog = MagicMock(return_value=self.cog)
        svc.notifier = MagicMock(board_changed=AsyncMock(), refresh_info=AsyncMock(),
                                 refresh_group_info=AsyncMock())
        svc.refresh_matching_tab_safe = AsyncMock()
        svc.refresh_target = AsyncMock()
        svc.refresh_targets = AsyncMock(return_value=[])
        svc._settle_clue_targets = AsyncMock(return_value=[])
        svc._refresh_header_if_fed_changed = AsyncMock()

    @property
    def plum(self):
        """The group as stored: like the real store, the fake hands out copies."""
        return self.groups[7]

    async def _sheet_list(self, file_id=None):
        return {"sheets": [{"properties": {"sheetId": int(tab), "title": title, "index": i}}
                           for i, (tab, title) in enumerate(self.tabs[file_id].items())]}

    async def _delete_sheet(self, page_id, file_id):
        if list(self.tabs[file_id]) == [str(page_id)]:
            raise HttpError(MagicMock(status=400), b"You can't remove all the sheets in a document.")
        del self.tabs[file_id][str(page_id)]

    async def _delete_puzzle_sheet(self, puzzle):
        assert not loc.has_own_file(puzzle)
        await self._delete_sheet(puzzle.google_page_id, puzzle.google_sheet_id)

    async def _add_tab(self, file_id, name, index=None):
        if name.casefold() in {title.casefold() for title in self.tabs[file_id].values()}:
            raise HttpError(MagicMock(status=400), b"A sheet with that name already exists.")
        assert index == 0
        self.tabs[file_id] = {"555": name, **self.tabs[file_id]}
        return 555

    def assert_file_kept(self):
        """The group lives on, and so does its spreadsheet."""
        assert self.plum.google_sheet_id == PLUM
        self.files.drop_group.assert_not_called()
        self.cog.trash_file.assert_not_awaited()
        self.cog.delete_file.assert_not_awaited()

    async def run(self, call):
        def group_by(**kw):
            key, value = next(iter(kw.items()))
            return next((copy.copy(g) for g in self.groups.values()
                         if getattr(g, key) == value), None)

        def commit(group):
            kept = self.groups[group.id].google_sheet_id     # only set_file writes it
            self.groups[group.id] = copy.copy(group)
            self.groups[group.id].google_sheet_id = kept

        def set_file(group_id, file_id):
            self.groups[group_id].google_sheet_id = file_id
        guild = MagicMock(categories=[MagicMock(id=900)])
        with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
                patch(f"{SERVICE}.SheetFilesDb") as files, patch(f"{SERVICE}.SheetsJsonDb"), \
                patch(f"{SERVICE}.TagGroupCategoryDb") as cats, \
                patch(f"{SERVICE}.drive_sharing") as sharing, \
                patch(f"{SERVICE}.RollupsJsonDb"), patch(f"{SERVICE}.EvidenceJsonDb"), \
                patch(f"{SERVICE}.HuntJsonDb"), patch(f"{SERVICE}.SheetMovesDb"), \
                patch(f"{SERVICE}.category_layout.primary_category", return_value=MagicMock()):
            gdb.get_by_attr.side_effect = group_by
            gdb.get_minimeta_group.return_value = None
            gdb.set_file.side_effect = set_file
            gdb.commit.side_effect = commit
            gdb.groups_of_file.side_effect = lambda _hunt, file_id: [
                copy.copy(g) for g in self.groups.values() if g.google_sheet_id == file_id]
            pdb.get_by_attr.side_effect = lambda **kw: self.puzzles.get(kw.get("id"))
            pdb.get_all_from_hunt.side_effect = lambda _hunt: list(self.puzzles.values())
            pdb.get_all_from_tag_group.side_effect = lambda gid: [
                p for p in self.puzzles.values() if gid in p.tags]
            pdb.get_minis.side_effect = lambda pid: [
                m for m in self.minis if m.id in self.puzzles and m.mini_of == pid]
            pdb.delete.side_effect = lambda pid: self.puzzles.pop(pid)
            cats.get_for_group.return_value = []
            self.files, self.sharing = files, sharing
            return await call(self.svc, guild)

    async def to_plain_group(self):
        return await self.run(lambda svc, guild: svc.convert_to_type(
            guild, self.hunt, self.damson, "Group", on_target="delete"))


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["groups", "files", "tabs"])
@pytest.mark.parametrize("target, notes", [
    ("Damson", "Plum"), ("Plum", "Plum (2)"), ("PLUM", "Plum (2)")],
    ids=["own name", "the group's name", "the group's name in capitals"])
async def test_deleting_the_only_puzzle_in_a_groups_file_leaves_a_notes_tab(mode, target, notes):
    """Google will not delete a file's last tab. A Metapuzzle made by mistake and
    turned into a Group with Delete is just that, and a target made with its
    group has the group's name, which its tab has too."""
    w = _LastTabWorld(mode, target)
    _group, summary = await w.to_plain_group()
    assert f"{target} was deleted." in summary
    assert w.puzzles == {} and w.tabs == {PLUM: {"555": notes}}
    w.files.set_notes_page.assert_called_once_with(10, PLUM, 555)
    w.assert_file_kept()


@pytest.mark.asyncio
async def test_a_target_with_minis_leaves_only_the_notes_tab():
    w = _LastTabWorld()
    mini = _puzzle(id=101, name="Stone", file=PLUM, shared=True, mini_of=100, channel_id=0)
    w.minis, w.puzzles[101] = [mini], mini
    w.tabs[PLUM]["1010"] = "Stone"
    await w.to_plain_group()
    assert w.puzzles == {} and w.tabs == {PLUM: {"555": "Plum"}}
    w.assert_file_kept()


@pytest.mark.asyncio
@pytest.mark.parametrize("other", ["another puzzle's", "the notes tab", "added by hand"])
async def test_a_file_with_any_other_tab_loses_only_the_puzzles(other):
    w = _LastTabWorld()
    w.tabs[PLUM]["777"] = other
    if other == "another puzzle's":
        w.puzzles[77] = _puzzle(id=77, name="Pip", file=PLUM, shared=True, tags=[7])
        w.puzzles[77].google_page_id = "777"
    await w.to_plain_group()
    assert 100 not in w.puzzles and w.tabs == {PLUM: {"777": other}}
    w.cog.create_blank_tab.assert_not_awaited()
    w.assert_file_kept()


@pytest.mark.asyncio
async def test_a_file_two_groups_share_is_kept_for_both():
    w = _LastTabWorld()
    w.groups[8] = make_round(id=8, name="Orchard")
    w.groups[8].google_sheet_id = PLUM
    await w.to_plain_group()
    assert w.puzzles == {} and w.tabs == {PLUM: {"555": "Plum"}}
    assert w.groups[8].google_sheet_id == PLUM
    w.assert_file_kept()


@pytest.mark.asyncio
@pytest.mark.parametrize("which", ["google_sheet_id", "solved_sheet_id"])
async def test_a_tab_in_the_hunts_own_spreadsheets_is_deleted_as_before(which):
    w = _LastTabWorld()
    setattr(w.hunt, which, PLUM)
    with pytest.raises(OldTargetNotDeleted):
        await w.to_plain_group()
    w.cog.sheet_list.assert_not_awaited()
    w.cog.create_blank_tab.assert_not_awaited()
    w.assert_file_kept()


@pytest.mark.asyncio
async def test_a_kept_target_deleted_later_leaves_a_notes_tab_too():
    """The same last tab, reached the other way: Keep, then !delete_puzzle."""
    w = _LastTabWorld()

    async def keep_then_delete(svc, guild):
        svc._has_contribution_table = AsyncMock(return_value=False)
        await svc.convert_to_type(guild, w.hunt, w.damson, "Group")
        await svc.delete_puzzle(guild, w.hunt, w.damson)
    await w.run(keep_then_delete)
    assert w.puzzles == {} and w.tabs == {PLUM: {"555": "Plum"}}
    w.assert_file_kept()


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", ["sheet_list", "create_blank_tab", "delete_puzzle_spreadsheet"])
async def test_a_google_failure_keeps_the_puzzle_and_a_retry_finishes(fails):
    """One failure at each step. The row stays, so !delete_puzzle can be run
    again, and that adds no second notes tab."""
    w = _LastTabWorld()
    step = getattr(w.cog, fails)
    works, step.side_effect = step.side_effect, HttpError(MagicMock(status=503), b"down")
    with pytest.raises(OldTargetNotDeleted, match="could not be deleted"):
        await w.to_plain_group()
    assert 100 in w.puzzles and "1000" in w.tabs[PLUM]
    step.side_effect = works
    await w.run(lambda svc, guild: svc.delete_puzzle(guild, w.hunt, w.damson))
    assert w.puzzles == {} and w.tabs == {PLUM: {"555": "Plum"}}
    w.assert_file_kept()


@pytest.mark.asyncio
async def test_a_swap_that_empties_the_groups_file_keeps_it():
    """!make_target with Delete, the new target's sheet being a file of its own."""
    w = _LastTabWorld()
    pip = _puzzle(id=77, name="Pip", file="PIPFILE", tags=[7], channel_id=0)
    pip.tag_edges = {7: {"feeds"}}
    w.puzzles[77] = pip

    async def swap(svc, guild):
        svc._make_target_in_place = AsyncMock()
        svc._targets_to_the_left = AsyncMock()
        return await svc.make_group_target(
            guild, w.hunt, copy.copy(w.plum), pip, old_target="delete")
    _group, _summary, deletion = await w.run(swap)
    assert deletion.deleted is True and w.tabs == {PLUM: {"555": "Plum"}}
    assert pip.google_sheet_id == "PIPFILE"
    w.assert_file_kept()


# --- rule 1's offer -------------------------------------------------------------

@pytest.mark.asyncio
async def test_giving_a_group_its_own_file_moves_its_target_out_and_names_the_new_file():
    svc, hunt = _service(), _hunt()
    svc.retire_group_file = AsyncMock(return_value="kept")
    big_top = make_round(id=8, name="Big Top", target_puzzle_id=200)
    big_top.google_sheet_id = PLUM
    target = _puzzle(id=200, file=PLUM, shared=True, is_target=True)

    async def moved(h, puzzle, kind, now=None):
        puzzle.google_sheet_id, puzzle.shared_file = "NEWFILE", False
        return {"ok": True, "url": "U", "moved": [200]}
    svc.move_block = AsyncMock(side_effect=moved)
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files, patch(f"{SERVICE}.SheetMovesDb") as moves:
        pdb.get_by_attr.return_value = target
        gdb.groups_of_file.side_effect = lambda _hunt, file: (
            [big_top] if file == "NEWFILE" else [_plum(), big_top])
        cog = MagicMock(rename_file=AsyncMock())
        svc._gsheet_cog = MagicMock(return_value=cog)

        result = await svc.give_group_own_file(hunt, big_top)

        assert result["ok"] is True
        cog.rename_file.assert_awaited_once_with("NEWFILE", "Big Top's Group Sheet")
        svc.move_block.assert_awaited_once_with(hunt, target, "own", now=None)
        files.make_group.assert_called_once_with(10, "NEWFILE", 8, False)
        moves.rekind_from.assert_called_once_with(10, "NEWFILE", "own", "group")
        gdb.set_file.assert_called_once_with(8, "NEWFILE")
    assert (big_top.google_sheet_id, target.shared_file) == ("NEWFILE", True)
    svc.retire_group_file.assert_awaited_once_with(hunt, PLUM)


@pytest.mark.asyncio
async def test_a_group_whose_file_is_its_alone_is_refused_and_nothing_moves():
    svc, hunt, plum = _service(), _hunt(), _plum()
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = _puzzle(id=100, file=PLUM, shared=True)
        gdb.groups_of_file.return_value = [plum]
        assert await svc.give_group_own_file(hunt, plum) == {
            "ok": False, "reason": "already_own"}
    svc.move_block.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_move_that_is_refused_leaves_the_groups_file_as_it_was():
    svc, hunt = _service(), _hunt()
    svc.move_block.return_value = {"ok": False, "reason": "solved"}
    big_top = make_round(id=8, target_puzzle_id=200)
    big_top.google_sheet_id = PLUM
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files:
        pdb.get_by_attr.return_value = _puzzle(id=200, file=PLUM, shared=True)
        gdb.groups_of_file.return_value = [_plum(), big_top]
        assert await svc.give_group_own_file(hunt, big_top) == {"ok": False, "reason": "solved"}
        gdb.set_file.assert_not_called()
        files.make_group.assert_not_called()
    assert big_top.google_sheet_id == PLUM


# --- a puzzle made in a group's file --------------------------------------------

def test_a_puzzle_made_in_a_groups_file_is_marked_as_placed():
    """Rule 2: its tab "doesn't move on its own". Without the flag its first
    move-tag onto another target would pull it out of the file it was made in."""
    import inspect

    from bot.core.puzzle_service import PuzzleService
    source = inspect.getsource(PuzzleService.create_puzzle)
    commit = source.index("PuzzleJsonDb.commit(new_puzzle)")
    mark = source.index("self._mark_sheet_moved(new_puzzle)")
    assert source.index("if sheet_location.in_group_file(new_puzzle):") < mark
    assert commit < mark                       # it needs its id first


# --- review 2026-12-25 ----------------------------------------------------------

async def _untag(svc, hunt, puzzle, group, edge):
    svc._schedule_sheet_return = MagicMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    with patch(f"{SERVICE}.HuntJsonDb") as hdb, patch(f"{SERVICE}.PuzzleJsonDb"), \
            patch(f"{SERVICE}.TagGroupJsonDb"), patch(f"{SERVICE}.unplace_all"):
        hdb.get_by_attr.return_value = hunt
        await svc.untag_from.__wrapped__(svc, puzzle, group, edge=edge)
    return svc._schedule_sheet_return


@pytest.mark.asyncio
async def test_only_an_untag_that_takes_a_feed_tag_away_can_send_a_sheet_back():
    """A puzzle that only informs its group, in the group's file, lost its
    place when ANY other tag of its was removed."""
    svc, hunt = _service(), _hunt()
    hall = _puzzle(file=PLUM, shared=True)
    hall.add_edge(7, "informs")
    hall.add_edge(7, "feeds")
    # Taking away one KIND of tag that is not the feed tag: nothing to decide.
    scheduled = await _untag(svc, hunt, hall, _plum(), "informs")
    scheduled.assert_not_called()

    scheduled = await _untag(svc, hunt, hall, _plum(), "feeds")
    scheduled.assert_called_once_with(hunt, hall)
    # (Taking a puzzle out of a group altogether also asks the question, since
    # a plain group's members have no feed tag: the answer then comes from
    # what is left, _still_in_a_group_of_its_file. See the plain-group tests.)


@pytest.mark.asyncio
async def test_a_solved_sheet_made_in_a_hunt_that_has_a_folder_goes_into_it():
    """A hunt switched back to tabs keeps its folder, and delete_hunt deletes
    by the folder: a solved spreadsheet left outside it would never be deleted."""
    svc = _service()
    cog = MagicMock(create_solved_sheet=AsyncMock(return_value="NEWSOLVED"), move_file=AsyncMock())
    svc._gsheet_cog = MagicMock(return_value=cog)
    hunt = _hunt("tabs")
    with patch(f"{SERVICE}.HuntJsonDb"), patch(f"{SERVICE}.drive_sharing"):
        await svc.create_hunt_solved_sheet(hunt)
        cog.move_file.assert_awaited_once_with("NEWSOLVED", "FOLDER")

        cog.move_file.reset_mock()
        plain = _hunt("tabs")
        plain.drive_folder_id = ""
        await svc.create_hunt_solved_sheet(plain)
        cog.move_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_another_groups_target_stays_in_that_groups_file():
    """M1 is G1's target, in G1's file, and feeds Plum. Collecting or moving
    into Plum's file must not take it: G1's file is G1's because M1 is in it."""
    svc, hunt, plum = _service(), _hunt(), _plum()
    m1 = _puzzle(id=50, file="G1FILE", shared=True, is_target=True)
    g1 = make_round(id=9, name="G1", target_puzzle_id=50)
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        gdb.groups_of_file.side_effect = lambda hunt_id, file_id: [g1] if file_id == "G1FILE" else []
        assert svc.sheet_move_precheck(hunt, m1) == "group_target"
        assert await svc.move_sheet_into_group(hunt, m1, plum) == {
            "ok": False, "reason": "group_target"}
        svc.move_block.assert_not_awaited()
        # A fold moving the folded group's OWN target says so, and it goes.
        assert (await svc.move_sheet_into_group(hunt, m1, plum, anchor_ok=True))["ok"] is True

        own = _puzzle(id=2, file="OWN2")
        solved_own = _puzzle(id=3, file="OWN3", solved=True)
        solved_tab = _puzzle(id=4, file="", solved=True)
        solved_elsewhere = _puzzle(id=5, file="G1FILE", shared=True, solved=True)
        pdb.get_by_attr.return_value = _puzzle(id=100, file=PLUM, shared=True)
        pdb.get_all_from_tag_group.return_value = [m1, own, solved_own, solved_tab,
                                                   solved_elsewhere]
        # Not M1 (an anchor), and of the solved ones only the one in its own file.
        assert [p.id for p in svc.collect_candidates(hunt, plum)] == [2, 3]


def test_the_precheck_names_what_can_be_told_from_the_puzzle_alone():
    svc, hunt = _service(), _hunt()
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb:
        gdb.groups_of_file.return_value = []
        assert svc.sheet_move_precheck(hunt, _puzzle()) is None
        assert svc.sheet_move_precheck(hunt, _puzzle(solved=True)) is None     # own file: collectable
        assert svc.sheet_move_precheck(hunt, _puzzle(mini_of=9)) == "mini"
        assert svc.sheet_move_precheck(hunt, _puzzle(file="", solved=True)) == "solved"
        across = _puzzle(file="")
        across.on_solved_sheet = True
        assert svc.sheet_move_precheck(hunt, across) == "on_solved_sheet"
        bare = _puzzle()
        bare.google_page_id = ""
        assert svc.sheet_move_precheck(hunt, bare) == "no_sheet"


@pytest.mark.asyncio
async def test_the_groups_own_file_move_uses_the_puzzle_the_caller_loaded():
    """after_block_move is given that same object: a second copy loaded inside
    kept the OLD address, and the pin was refreshed with a link to a note."""
    svc, hunt = _service(), _hunt()
    svc.retire_group_file = AsyncMock()
    big_top = make_round(id=8, target_puzzle_id=200)
    big_top.google_sheet_id = PLUM
    loaded = _puzzle(id=200, file=PLUM, shared=True)
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
            patch(f"{SERVICE}.SheetFilesDb"), patch(f"{SERVICE}.SheetMovesDb"):
        gdb.groups_of_file.return_value = [_plum(), big_top]
        await svc.give_group_own_file(hunt, big_top, target=loaded)
        pdb.get_by_attr.assert_not_called()
    assert svc.move_block.await_args.args[1] is loaded


# --- agreed 2026-12-25: it stays while it is still tagged into a group of its file ---

@pytest.mark.asyncio
async def test_it_stays_while_it_still_has_any_tag_into_a_group_of_its_file():
    """Hint informs Plum and is a tab in Plum's file. Its feed tag onto Big Top
    is removed: nothing about its place in Plum changed, so its sheet stays."""
    import bot.core.puzzle_service as service
    svc, hunt = _service(), _hunt()
    hint = _puzzle(file=PLUM, shared=True)
    hint.add_edge(7, "informs")
    back = AsyncMock()
    service.TagGroupJsonDb.groups_of_file.return_value = [_plum()]
    with patch.object(sheet_ops, "return_to_ungrouped", back):
        svc._schedule_sheet_return(hunt, hint)
        await _settle()
    back.assert_not_awaited()
    # And decided the same way once the locks are held.
    assert await svc.return_sheet_to_ungrouped(hunt, hint) == {"ok": False, "reason": "not_needed"}
    svc.move_block.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_tag_into_a_group_of_some_other_file_does_not_keep_it():
    """It is in Plum's file but tagged only into Big Top, whose file is another."""
    import bot.core.puzzle_service as service
    svc, hunt = _service(), _hunt()
    hint = _puzzle(file=PLUM, shared=True)
    hint.add_edge(8, "informs")
    service.TagGroupJsonDb.groups_of_file.return_value = [_plum()]      # only Plum (7) names it
    with patch(f"{SERVICE}.PuzzleJsonDb"):
        result = await svc.return_sheet_to_ungrouped(hunt, hint)
    assert result["ok"] is True
    svc.move_block.assert_awaited_once_with(hunt, hint, "own", now=None)


# --- agreed 2026-12-25: converting a target back to a puzzle is deleting its group ---

async def _convert(mode):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.safe_rename = AsyncMock()
    svc._spawn_sheet_task = MagicMock()
    hunt = _hunt(mode)
    meta = make_puzzle(id=100, is_target=True, channel_id=901, tags=[7])
    hall, kid = make_puzzle(id=1, name="Hall"), make_puzzle(id=4, name="Kid")
    plum = _plum()
    after = MagicMock(return_value="CORO")
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb, patch(f"{SERVICE}.TagGroupJsonDb") as gdb, \
            patch(f"{SERVICE}.TagGroupCategoryDb"), \
            patch(f"{SERVICE}.category_layout.is_split", return_value=False), \
            patch.object(sheet_ops, "after_group_deleted", after):
        gdb.get_by_attr.return_value = plum
        pdb.get_all_from_tag_group.return_value = [meta, hall, kid]
        pdb.get_minis.return_value = []
        await svc.convert_to_puzzle(MagicMock(), hunt, meta)
    return svc, hunt, after


@pytest.mark.asyncio
async def test_converting_a_groups_target_back_sends_its_members_home_in_a_groups_hunt():
    svc, hunt, after = await _convert("groups")
    # The group's file and its members other than the puzzle itself, as when a
    # group is deleted keeping its puzzles.
    after.assert_called_once_with(svc, hunt, PLUM, [1, 4])
    svc._spawn_sheet_task.assert_called_once()
    assert svc._spawn_sheet_task.call_args.args[0] == "CORO"


@pytest.mark.asyncio
async def test_converting_a_groups_target_back_moves_no_sheet_in_a_files_hunt():
    svc, _hunt_obj, after = await _convert("files")
    after.assert_not_called()
    svc._spawn_sheet_task.assert_not_called()


@pytest.mark.asyncio
async def test_a_file_with_one_puzzle_left_is_that_puzzles_own_again():
    """Plum Meta was converted back to a puzzle and its feeders have gone to
    files of their own: what is left is Plum Meta's own file, as it began."""
    svc, hunt = _service(), _hunt()
    g, p, f, m = _retire_world()
    left = _puzzle(id=100, file=PLUM, shared=True)
    its_mini = _puzzle(id=101, file=PLUM, shared=True, mini_of=100)
    with g as gdb, p as pdb, f as files, m as moves:
        gdb.groups_of_file.return_value = []
        pdb.get_by_attr.return_value = left
        pdb.get_all_from_hunt.return_value = [left, its_mini, _puzzle(id=9, file="OWN9")]
        assert await svc.retire_group_file(hunt, PLUM) == "own_again"
        files.drop_group.assert_called_once_with(10, PLUM)
        files.sync_hunt.assert_called_once_with(10)       # it is recorded as 'own' again
        moves.rekind_from.assert_not_called()             # its notes stay tab notes

        # Two puzzles still in it: it stays a shared file.
        files.drop_group.reset_mock()
        pdb.get_all_from_hunt.return_value = [left, _puzzle(id=5, file=PLUM, shared=True)]
        assert await svc.retire_group_file(hunt, PLUM) == "in_use"
        files.drop_group.assert_not_called()


# --- ungrouped puzzles together in the hunt's spreadsheet (user, 2026-12-25) ---

def test_the_setting_is_a_groups_default_and_on_unless_turned_off():
    assert loc.ungrouped_share_hunt_sheet(_hunt("groups", shared=True)) is True
    assert loc.ungrouped_share_hunt_sheet(_hunt("groups", shared=False)) is False
    # A files or tabs hunt is not changed by it, whatever it says.
    assert loc.ungrouped_share_hunt_sheet(_hunt("files", shared=True)) is False
    assert loc.ungrouped_share_hunt_sheet(_hunt("tabs", shared=True)) is False
    assert loc.ungrouped_share_hunt_sheet(None) is False
    assert (loc.ungrouped_kind(_hunt(shared=True)), loc.ungrouped_kind(_hunt(shared=False))) == (
        "hunt", "own")
    # A hunt record read before the column existed: the default, shared.
    from bot.store.hunt_data import HuntData
    assert HuntData.import_dict({"sheet_mode": "groups"}).shared_unassigned_sheet is True
    assert HuntData.import_dict({"shared_unassigned_sheet": 0}).shared_unassigned_sheet is False
    assert HuntData.import_dict({"shared_unassigned_sheet": 1}).shared_unassigned_sheet is True


def test_a_puzzle_with_no_sheet_reads_as_a_tab_when_ungrouped_ones_share():
    """So reconcile recreates its TAB, not a file. A target is the exception:
    its sheet is always a file (its group's)."""
    shared, each = _hunt(shared=True), _hunt(shared=False)
    bare = make_puzzle(id=1)
    bare.google_sheet_id, bare.google_page_id = "", ""
    assert loc.in_own_file(shared, bare) is False
    assert loc.in_own_file(each, bare) is True
    bare.is_target = True
    assert loc.in_own_file(shared, bare) is True


@pytest.mark.asyncio
async def test_the_return_goes_to_the_hunts_spreadsheet_when_ungrouped_ones_share():
    svc, hunt = _service(), _hunt(shared=True)
    hall = _puzzle(file=PLUM, shared=True)
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        result = await svc.return_sheet_to_ungrouped(hunt, hall)
    assert result["ok"] is True
    svc.move_block.assert_awaited_once_with(hunt, hall, "hunt", now=None)
    pdb.mark_sheet_moved_once.assert_called_once_with(1, False)


@pytest.mark.asyncio
async def test_a_tab_of_the_hunts_spreadsheet_follows_its_first_move_into_the_groups_file():
    svc, hunt, plum = _service(), _hunt(shared=True), _plum()
    hall = _puzzle(file="")                     # a tab in the hunt's spreadsheet
    hall.add_edge(7, "feeds")
    with patch(f"{SERVICE}.PuzzleJsonDb"):
        result = await svc.follow_first_feed(hunt, hall, plum)
    assert result["ok"] is True
    svc.move_block.assert_awaited_once_with(hunt, hall, "group", PLUM, now=None)


@pytest.mark.asyncio
async def test_a_promoted_tab_stays_in_the_file_it_is_in():
    """User, 2026-12-25: promoting a puzzle leaves its tab where it is. A tab
    of the hunt's spreadsheet is not moved to a file of its own for it; that
    is an offer someone accepts (sheet_ops.group_own_file)."""
    svc, hunt, plum = _service(), _hunt(shared=True), _plum(file="")
    svc.ensure_group_file = AsyncMock(
        return_value={"ok": False, "reason": "target_not_in_a_file"})
    svc._targets_to_the_left = AsyncMock()
    form = AsyncMock()
    with patch.object(sheet_ops, "form_group_file", form):
        await svc._group_gained_target(hunt, plum)
        await _settle()
    form.assert_not_awaited()
    svc.move_block.assert_not_awaited()
    # It is only moved along its own tab bar, to sit with the other targets.
    svc._targets_to_the_left.assert_awaited_once_with(hunt, plum)


@pytest.mark.asyncio
async def test_a_tab_promoted_in_the_hunts_spreadsheet_goes_to_sit_with_the_targets():
    """A NEW target's tab is made after the last unsolved target's; a puzzle
    promoted where it was used to stay among the ordinary tabs. In every mode."""
    svc, hunt = _service(), _hunt("tabs")
    cog = MagicMock()
    cog.spreadsheet_of = lambda obj: "HUNTSHEET"
    cog.compute_insert_index = AsyncMock(return_value=4)
    cog.move_tabs_to_index = AsyncMock()
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": n, "title": str(n), "index": i}}
        for i, n in enumerate([1, 2, 3, 900, 901, 600, 601, 602])]})
    svc._gsheet_cog = MagicMock(return_value=cog)
    target = _puzzle(id=60, file="", is_target=True)
    target.google_page_id = "600"
    from bot.store.puzzle_data import AdditionalSheetData
    target.additional_sheets = [AdditionalSheetData(id=7, puzzle_id=60, google_page_id="601")]
    mini = _puzzle(id=61, file="", mini_of=60)
    mini.google_page_id, mini.additional_sheets = "602", []
    other = _puzzle(id=9, file="")
    group = make_round(id=12, target_puzzle_id=60)
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = target
        pdb.get_all_from_hunt.return_value = [target, other]
        pdb.get_minis.return_value = [mini]

        await svc._targets_to_the_left(hunt, group)

        # Its place is worked out among the OTHER puzzles' tabs.
        assert cog.compute_insert_index.await_args.args == (True, [other])
        # The tab, its extra sheet and its subpuzzle's tab, together.
        cog.move_tabs_to_index.assert_awaited_once_with("HUNTSHEET", ["600", "601", "602"], 4)

        # Already at or left of its place, or on the solved spreadsheet: not moved.
        cog.move_tabs_to_index.reset_mock()
        cog.compute_insert_index.return_value = 5
        await svc._targets_to_the_left(hunt, group)
        target.on_solved_sheet = True
        cog.compute_insert_index.return_value = 0
        await svc._targets_to_the_left(hunt, group)
        cog.move_tabs_to_index.assert_not_awaited()


# --- a group's file made for a move that then failed is taken back ---------------

@pytest.mark.asyncio
async def test_a_file_made_for_a_failed_move_is_the_targets_own_again():
    svc, hunt, plum = _service(), _hunt("files"), _plum()
    target = _puzzle(id=100, file=PLUM, shared=True, is_target=True)
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files, patch(f"{SERVICE}.SheetMovesDb") as moves:
        gdb.groups_of_file.return_value = [plum]
        pdb.get_all_from_hunt.return_value = [target, _puzzle(id=9, file="OWN9")]

        assert await svc.undo_group_file(hunt, plum) is True

        gdb.set_file.assert_called_once_with(7, "")
        files.drop_group.assert_called_once_with(10, PLUM)
        moves.rekind_from.assert_called_once_with(10, PLUM, "group", "own")
        files.sync_hunt.assert_called_once_with(10)
    assert plum.google_sheet_id == ""


@pytest.mark.asyncio
async def test_a_file_something_else_has_arrived_in_is_not_taken_back():
    svc, hunt, plum = _service(), _hunt("files"), _plum()
    target = _puzzle(id=100, file=PLUM, shared=True, is_target=True)
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files:
        gdb.groups_of_file.return_value = [plum]
        pdb.get_all_from_hunt.return_value = [target, _puzzle(id=4, file=PLUM, shared=True)]
        assert await svc.undo_group_file(hunt, plum) is False      # another puzzle's tab
        gdb.groups_of_file.return_value = [plum, make_round(id=8)]
        pdb.get_all_from_hunt.return_value = [target]
        assert await svc.undo_group_file(hunt, plum) is False      # another group names it
        gdb.set_file.assert_not_called()
        files.drop_group.assert_not_called()
    assert plum.google_sheet_id == PLUM


@pytest.mark.asyncio
async def test_a_plain_groups_new_file_made_for_a_failed_move_is_deleted():
    svc, hunt, plain = _service(), _hunt("files"), _plain(file="NEWGROUPFILE")
    cog = _file_cog()
    svc._gsheet_cog = MagicMock(return_value=cog)
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files, patch(f"{SERVICE}.SheetMovesDb") as moves:
        gdb.groups_of_file.return_value = [plain]
        pdb.get_all_from_hunt.return_value = []
        assert await svc.undo_group_file(hunt, plain) is True
        cog.delete_file.assert_awaited_once_with("NEWGROUPFILE")
        files.drop_group.assert_called_once_with(10, "NEWGROUPFILE")
        moves.rekind_from.assert_not_called()


def _form_world(target, group):
    svc = MagicMock()
    svc.notifier.board_changed = AsyncMock()
    svc.after_block_move = AsyncMock()

    async def moved(hunt, puzzle, kind):
        puzzle.google_sheet_id = "NEWOWN"
        return {"ok": True, "url": "U", "moved": [puzzle.id]}
    svc.move_block = AsyncMock(side_effect=moved)

    async def ensure(hunt, g):
        g.google_sheet_id = target.google_sheet_id
        return {"ok": True, "file_id": target.google_sheet_id, "made": True, "joined": False}
    svc.ensure_group_file = AsyncMock(side_effect=ensure)
    patchers = [patch("bot.core.sheet_ops.PuzzleJsonDb"), patch("bot.core.sheet_ops.TagGroupJsonDb"),
                patch("bot.core.sheet_ops.with_minis_lock_ids", side_effect=lambda pid: {pid})]
    pdb, gdb, _ = [p.start() for p in patchers]
    pdb.get_by_attr.return_value = target
    gdb.get_by_attr.return_value = group
    return svc, patchers


@pytest.mark.asyncio
async def test_forming_a_groups_file_moves_the_targets_tab_out_then_names_the_file():
    hunt, plum = _hunt(shared=True), _plum(file="")
    target = _puzzle(id=100, file="", is_target=True)
    svc, patchers = _form_world(target, plum)
    try:
        result = await sheet_ops.form_group_file(svc, hunt, 7)
    finally:
        for p in patchers:
            p.stop()

    assert result["ok"] is True
    svc.move_block.assert_awaited_once_with(hunt, target, "own")
    svc.ensure_group_file.assert_awaited_once_with(hunt, plum)
    assert plum.google_sheet_id == "NEWOWN"
    svc.after_block_move.assert_awaited_once_with(hunt, target)     # its link changed


@pytest.mark.asyncio
async def test_forming_does_nothing_for_a_group_that_already_has_a_file():
    hunt, plum = _hunt(shared=True), _plum()
    svc, patchers = _form_world(_puzzle(id=100, file=PLUM, shared=True), plum)
    try:
        assert await sheet_ops.form_group_file(svc, hunt, 7) == {
            "ok": False, "reason": "not_needed"}
    finally:
        for p in patchers:
            p.stop()
    svc.move_block.assert_not_awaited()


def test_only_a_group_whose_target_is_an_unsolved_tab_of_the_hunts_sheet_is_offered_a_file():
    from bot.core.puzzle_service import PuzzleService
    hunt = _hunt(shared=True)
    tab = _puzzle(id=100, file="", is_target=True)
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = tab
        assert PuzzleService.target_is_a_hunt_tab(hunt, _plum(file="")) is True
        assert PuzzleService.target_is_a_hunt_tab(hunt, _plum()) is False          # has a file
        tab.solved = True
        assert PuzzleService.target_is_a_hunt_tab(hunt, _plum(file="")) is False   # solved: stays
        tab.solved = False
        no_folder = _hunt(shared=True)
        no_folder.drive_folder_id = ""
        assert PuzzleService.target_is_a_hunt_tab(no_folder, _plum(file="")) is False
        pdb.get_by_attr.return_value = _puzzle(id=100, file="OWN100", is_target=True)
        assert PuzzleService.target_is_a_hunt_tab(hunt, _plum(file="")) is False   # in a file


# --- a plain group gets a spreadsheet of its own (user, 2026-12-25) -------------

def _plain(file=""):
    g = make_round(id=30, name="Loose Ends", target_puzzle_id=0)
    g.google_sheet_id = file
    return g


def _file_cog():
    cog = MagicMock()
    cog.new_empty_file = AsyncMock(return_value=("NEWGROUPFILE", [{"sheetId": 1}]))
    cog.create_blank_tab = AsyncMock(return_value=4242)
    cog.finish_empty_file = AsyncMock()
    cog.delete_file = AsyncMock()
    return cog


@pytest.mark.asyncio
async def test_a_plain_groups_file_is_made_with_a_notes_tab_named_after_the_group():
    svc, hunt, plain = _service(), _hunt(), _plain()
    cog = _file_cog()
    svc._gsheet_cog = MagicMock(return_value=cog)
    with patch(f"{SERVICE}.SheetFilesDb") as files, patch(f"{SERVICE}.TagGroupJsonDb") as gdb, \
            patch(f"{SERVICE}.PuzzleJsonDb"):
        gdb.get_by_attr.return_value = plain
        result = await svc.ensure_group_file(hunt, plain)

        assert result == {"ok": True, "file_id": "NEWGROUPFILE", "made": True, "joined": False}
        cog.new_empty_file.assert_awaited_once_with("Loose Ends's Group Sheet", "FOLDER")
        # The notes tab first (a spreadsheet cannot be empty), THEN the
        # template's own tabs are removed.
        cog.create_blank_tab.assert_awaited_once_with("NEWGROUPFILE", "Loose Ends", 0)
        cog.finish_empty_file.assert_awaited_once_with("NEWGROUPFILE", [{"sheetId": 1}])
        files.make_group.assert_called_once_with(10, "NEWGROUPFILE", 30, False)
        files.set_notes_page.assert_called_once_with(10, "NEWGROUPFILE", 4242)
        gdb.set_file.assert_called_once_with(30, "NEWGROUPFILE")
    assert plain.google_sheet_id == "NEWGROUPFILE"


@pytest.mark.asyncio
async def test_two_first_moves_into_a_plain_group_make_one_file():
    """Each holds its own copy of the group, read before either file existed."""
    svc, hunt = _service(), _hunt()
    cog, saved = _file_cog(), {"file": ""}

    async def slow_file(*_args):
        for _ in range(5):
            await asyncio.sleep(0)
        return f"FILE{cog.new_empty_file.await_count}", [{"sheetId": 1}]
    cog.new_empty_file.side_effect = slow_file
    svc._gsheet_cog = MagicMock(return_value=cog)
    first, second = _plain(), _plain()
    with patch(f"{SERVICE}.SheetFilesDb"), patch(f"{SERVICE}.TagGroupJsonDb") as gdb, \
            patch(f"{SERVICE}.PuzzleJsonDb"):
        gdb.get_by_attr.side_effect = lambda id: _plain(saved["file"])
        gdb.set_file.side_effect = lambda _id, file_id: saved.update(file=file_id)
        results = await asyncio.gather(svc.ensure_group_file(hunt, first),
                                       svc.ensure_group_file(hunt, second))
    cog.new_empty_file.assert_awaited_once()
    cog.create_blank_tab.assert_awaited_once()
    assert [r["file_id"] for r in results] == ["FILE1", "FILE1"]
    assert [r["made"] for r in results] == [True, False]
    assert (first.google_sheet_id, second.google_sheet_id) == ("FILE1", "FILE1")


@pytest.mark.asyncio
async def test_a_plain_group_deleted_meanwhile_gets_no_file():
    svc, cog = _service(), _file_cog()
    svc._gsheet_cog = MagicMock(return_value=cog)
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch(f"{SERVICE}.PuzzleJsonDb"):
        gdb.get_by_attr.return_value = None
        assert await svc.ensure_group_file(_hunt(), _plain()) == {"ok": False, "reason": "no_group"}
    cog.new_empty_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_plain_groups_file_that_cannot_be_finished_is_not_left_behind():
    svc, hunt, plain = _service(), _hunt(), _plain()
    cog = _file_cog()
    cog.create_blank_tab.side_effect = RuntimeError("Sheets 500")
    svc._gsheet_cog = MagicMock(return_value=cog)
    with patch(f"{SERVICE}.SheetFilesDb") as files, patch(f"{SERVICE}.TagGroupJsonDb") as gdb, \
            patch(f"{SERVICE}.PuzzleJsonDb"):
        gdb.get_by_attr.return_value = plain
        assert await svc.ensure_group_file(hunt, plain) == {"ok": False, "reason": "sheets_error"}
        cog.delete_file.assert_awaited_once_with("NEWGROUPFILE")
        files.make_group.assert_not_called()
        gdb.set_file.assert_not_called()
    assert plain.google_sheet_id == ""


@pytest.mark.asyncio
async def test_a_plain_group_in_a_hunt_with_no_folder_can_have_no_file():
    svc, plain = _service(), _plain()
    hunt = _hunt()
    hunt.drive_folder_id = ""
    with patch(f"{SERVICE}.PuzzleJsonDb"):
        assert await svc.ensure_group_file(hunt, plain) == {"ok": False, "reason": "no_folder"}


@pytest.mark.asyncio
async def test_a_plain_group_gets_its_file_when_made_in_a_groups_hunt_only():
    svc, plain = _service(), _plain()
    svc.ensure_group_file = AsyncMock(return_value={"ok": True})
    await svc._group_formed_without_target(_hunt("files"), plain)
    svc.ensure_group_file.assert_not_awaited()
    hunt = _hunt("groups")
    await svc._group_formed_without_target(hunt, plain)
    svc.ensure_group_file.assert_awaited_once_with(hunt, plain)
    # A file that could not be made does not fail the group.
    svc.ensure_group_file = AsyncMock(side_effect=RuntimeError("Drive 500"))
    await svc._group_formed_without_target(hunt, plain)


@pytest.mark.asyncio
async def test_nothing_is_placed_to_the_left_of_a_groups_notes_tab():
    """A target added to a plain group's spreadsheet goes after the notes tab,
    which stays first."""
    svc, hunt = _service(), _hunt()
    cog = MagicMock()
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 4242, "title": "Loose Ends", "index": 0}},
        {"properties": {"sheetId": 11, "title": "Hall", "index": 1}}]})
    with patch(f"{SERVICE}.SheetFilesDb") as files, patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        pdb.get_all_from_hunt.return_value = []
        files.row_of.return_value = {"notes_page_id": "4242"}
        assert await svc._group_file_target_index(cog, hunt, "NEWGROUPFILE") == 1
        files.row_of.return_value = {"notes_page_id": ""}
        assert await svc._group_file_target_index(cog, hunt, "NEWGROUPFILE") == 0


@pytest.mark.asyncio
async def test_leaving_a_plain_group_sends_the_sheet_back_as_losing_a_feed_tag_does():
    """Its members have no feed tag to lose: taking a puzzle out of the group
    altogether is what schedules the return. Removing one KIND of tag that is
    not a feed tag (an informs tag, the group kept) does not."""
    svc, hunt, plain = _service(), _hunt(), _plain(file="NEWGROUPFILE")
    hall = _puzzle(file="NEWGROUPFILE", shared=True)
    hall.add_edge(30, "none")
    scheduled = await _untag(svc, hunt, hall, plain, None)
    scheduled.assert_called_once_with(hunt, hall)

    hall.add_edge(30, "informs")
    scheduled = await _untag(svc, hunt, hall, plain, "informs")
    scheduled.assert_not_called()


# --- the sheet choice for a new target (user, 2026-12-25) -----------------------

async def _make_group(svc, hunt, sheet_group, ensure):
    svc.ensure_group_file = AsyncMock(side_effect=ensure)
    svc._group_gained_target = AsyncMock()
    target = make_puzzle(id=200, name="Big Top", is_target=True)
    svc.create_puzzle = AsyncMock(return_value=target)
    guild = MagicMock()
    template = MagicMock(id=hunt.category_id, position=1)
    new_category = MagicMock(id=777, channels=[])
    new_category.edit = AsyncMock()
    template.clone = AsyncMock(return_value=new_category)
    guild.categories = [template]
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=444, position=3))
    with patch(f"{SERVICE}.TagGroupJsonDb") as gdb, patch("bot.core.group_chat.TagGroupJsonDb"), \
            patch(f"{SERVICE}.PuzzleJsonDb") as pdb, \
            patch(f"{SERVICE}.get_or_create_channel", AsyncMock(return_value=(MagicMock(), True))), \
            patch(f"{SERVICE}.discord.utils.get",
                  side_effect=lambda items, **kw: template if kw.get("id") == hunt.category_id else None):
        gdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        gdb.commit.side_effect = lambda g: setattr(g, "id", 8)
        group, puzzle = await svc.create_tag_group.__wrapped__(
            svc, guild, hunt, "Big Top", sheet_group=sheet_group)
    return group, puzzle


@pytest.mark.asyncio
async def test_a_new_target_asked_into_another_groups_sheet_is_made_there_and_shares_it():
    svc, plum = _service(), _plum()
    hunt = _hunt("files")                       # asked by name: any mode
    hunt.category_id = 500

    async def ensure(h, group):
        if group is plum:
            return {"ok": True, "file_id": PLUM, "made": False, "joined": False}
        group.google_sheet_id = PLUM
        return {"ok": True, "file_id": PLUM, "made": False, "joined": True}
    group, _ = await _make_group(svc, hunt, plum, ensure)

    assert svc.create_puzzle.await_args.kwargs["sheet_file"] == PLUM
    assert svc.create_puzzle.await_args.kwargs["is_meta"] is True
    # The new group is given the file by name, not left to the mode's default.
    assert [c.args[1] for c in svc.ensure_group_file.await_args_list] == [plum, group]
    svc._group_gained_target.assert_not_awaited()
    assert group.google_sheet_id == PLUM


@pytest.mark.asyncio
async def test_a_new_target_gets_a_sheet_of_its_own_by_default():
    svc = _service()
    hunt = _hunt("groups")
    hunt.category_id = 500
    group, _ = await _make_group(svc, hunt, None, AsyncMock())

    assert svc.create_puzzle.await_args.kwargs["sheet_file"] == ""
    svc.ensure_group_file.assert_not_awaited()
    svc._group_gained_target.assert_awaited_once_with(hunt, group)


@pytest.mark.asyncio
async def test_asking_for_a_group_that_can_have_no_sheet_creates_nothing():
    svc, plum = _service(), _plum(file="")
    hunt = _hunt("files")
    hunt.category_id = 500

    async def ensure(h, group):
        return {"ok": False, "reason": "target_not_in_a_file"}
    with pytest.raises(RuntimeError, match="no_group_file"):
        await _make_group(svc, hunt, plum, ensure)
    svc.create_puzzle.assert_not_awaited()
