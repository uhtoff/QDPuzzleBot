"""The deliberate sheet moves as both edges run them (bot/core/sheet_ops.py),
and the three service methods under them (sheet engine stage 4).

Plum (group 7) has target Plum Meta (100) and members Hall (1, with subpuzzles
2 and 3), Kid (4) and Done (5). What matters here is WHICH locks are held WHEN:
the group's file is made under the target's lock, each puzzle moves under its
own and its subpuzzles', and the follow-ups run with none held.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import locks, sheet_ops
from tests.conftest import make_hunt, make_puzzle, make_round

OPS = "bot.core.sheet_ops"
SERVICE = "bot.core.puzzle_service"
MINIS = {1: {1, 2, 3}}


def _held():
    return sorted(pid for pid, lock in locks._PUZZLE_LOCKS.items() if lock.locked())


class _World:
    def __init__(self, group_file=""):
        self.hunt = make_hunt(sheet_mode="files", drive_folder_id="FOLDER")
        self.group = make_round(id=7, name="Plum", target_puzzle_id=100)
        self.group.google_sheet_id = group_file
        self.puzzles = {pid: make_puzzle(id=pid, name=name) for pid, name in
                        ((1, "Hall"), (4, "Kid"), (5, "Done"), (100, "Plum Meta"))}
        self.log = []          # (what, locks held at that moment)
        self.moved_with = []   # keyword arguments of each move
        self.results = {}      # puzzle id -> move result (default: ok)
        self.service = MagicMock()

        async def ensure(hunt, group):
            self.log.append(("ensure", _held()))
            group.google_sheet_id = "PLUMFILE"
            return {"ok": True, "file_id": "PLUMFILE", "made": True, "joined": False}
        self.service.ensure_group_file = AsyncMock(side_effect=ensure)

        self.service.sheet_move_precheck = MagicMock(return_value=None)

        async def move(hunt, puzzle, group=None, **kw):
            self.moved_with.append(kw)
            self.log.append((f"move {puzzle.id}", _held()))
            result = self.results.get(puzzle.id, {"ok": True, "url": "U", "moved": [puzzle.id]})
            if isinstance(result, Exception):
                raise result
            return dict(result)
        self.service.move_sheet_into_group = AsyncMock(side_effect=move)
        self.service.give_own_file = AsyncMock(side_effect=move)

        async def after(hunt, puzzle):
            self.log.append((f"after {puzzle.id}", _held()))
        self.service.after_block_move = AsyncMock(side_effect=after)
        self.service.notifier.board_changed = AsyncMock()
        self.service.collect_candidates = MagicMock(
            side_effect=lambda hunt, group: [self.puzzles[p] for p in (1, 4, 5)])
        self._patchers = [patch(f"{OPS}.PuzzleJsonDb"), patch(f"{OPS}.TagGroupJsonDb"),
                          patch(f"{OPS}.with_minis_lock_ids",
                                side_effect=lambda pid: MINIS.get(pid, {pid}))]

    def __enter__(self):
        pdb, gdb, _ = [p.start() for p in self._patchers]
        pdb.get_by_attr.side_effect = lambda **kw: self.puzzles.get(kw.get("id"))
        gdb.get_by_attr.side_effect = lambda **kw: self.group if kw.get("id") == 7 else None
        return self

    def __exit__(self, *exc):
        for p in self._patchers:
            p.stop()


@pytest.mark.asyncio
async def test_move_into_group_makes_the_file_under_the_targets_lock_then_moves():
    with _World() as w:
        result = await sheet_ops.move_into_group(w.service, w.hunt, 1, 7)

        assert result == {"ok": True, "url": "U", "moved": [1], "file_made": True,
                          "group": "Plum"}
        assert w.log == [("ensure", [100]),          # the target's lock, alone
                         ("move 1", [1, 2, 3]),      # the puzzle's and its subpuzzles'
                         ("after 1", [])]            # the follow-ups hold none
        w.service.move_sheet_into_group.assert_awaited_once_with(
            w.hunt, w.puzzles[1], w.group)


@pytest.mark.asyncio
async def test_a_move_that_can_be_refused_from_the_puzzle_alone_makes_no_group_file():
    """Review 2026-12-25: making a group's file is permanent (new puzzles in the
    group then go there). A subpuzzle's move was never going to happen, so it
    must not be the cause of one."""
    with _World() as w:
        w.service.sheet_move_precheck = MagicMock(return_value="mini")
        assert await sheet_ops.move_into_group(w.service, w.hunt, 1, 7) == {
            "ok": False, "reason": "mini"}
        w.service.ensure_group_file.assert_not_awaited()
        w.service.move_sheet_into_group.assert_not_awaited()
        assert w.log == []


@pytest.mark.asyncio
async def test_a_group_that_has_a_file_takes_no_target_lock():
    with _World(group_file="PLUMFILE") as w:
        result = await sheet_ops.move_into_group(w.service, w.hunt, 4, 7)
        assert "file_made" not in result
        assert w.log == [("move 4", [4]), ("after 4", [])]
        w.service.ensure_group_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_refused_move_runs_no_follow_ups():
    with _World(group_file="PLUMFILE") as w:
        w.results[4] = {"ok": False, "reason": "already_there"}
        result = await sheet_ops.move_into_group(w.service, w.hunt, 4, 7)
        assert (result["ok"], result["reason"]) == (False, "already_there")
        w.service.after_block_move.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_group_that_has_gone_is_refused_before_any_lock():
    with _World() as w:
        assert await sheet_ops.move_into_group(w.service, w.hunt, 1, 999) == {
            "ok": False, "reason": "no_group"}
        assert w.log == []


@pytest.mark.asyncio
async def test_a_plain_groups_file_is_made_with_no_target_lock_to_take():
    """A group with no target used to be refused here. It now gets a file of
    its own (user, 2026-12-25); there is no target whose lock could guard it."""
    with _World() as w:
        w.group.target_puzzle_id = 0
        result = await sheet_ops.move_into_group(w.service, w.hunt, 1, 7)
        assert result["ok"] is True and result["file_made"] is True
        assert w.log == [("ensure", []), ("move 1", [1, 2, 3]), ("after 1", [])]


@pytest.mark.asyncio
async def test_a_refused_file_stops_the_move():
    with _World() as w:
        w.service.ensure_group_file = AsyncMock(
            return_value={"ok": False, "reason": "target_not_in_a_file"})
        assert await sheet_ops.collect_group(w.service, w.hunt, 7) == {
            "ok": False, "reason": "target_not_in_a_file"}
        w.service.move_sheet_into_group.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_puzzle_that_has_gone_is_refused():
    with _World(group_file="PLUMFILE") as w:
        assert await sheet_ops.own_file_again(w.service, w.hunt, 77) == {
            "ok": False, "reason": "no_puzzle"}


@pytest.mark.asyncio
async def test_own_file_again_holds_the_puzzles_and_subpuzzles_locks():
    with _World() as w:
        result = await sheet_ops.own_file_again(w.service, w.hunt, 1)
        assert result["ok"] is True
        assert w.log == [("move 1", [1, 2, 3]), ("after 1", [])]
        w.service.give_own_file.assert_awaited_once_with(w.hunt, w.puzzles[1])


@pytest.mark.asyncio
async def test_collect_moves_each_member_under_its_own_locks_one_at_a_time():
    with _World() as w:
        result = await sheet_ops.collect_group(w.service, w.hunt, 7)

        assert result == {"ok": True, "group": "Plum",
                          "file_url": "https://docs.google.com/spreadsheets/d/PLUMFILE",
                          "file_made": True, "moved": ["Hall", "Kid", "Done"], "failed": []}
        assert w.log == [("ensure", [100]),
                         ("move 1", [1, 2, 3]), ("after 1", []),
                         ("move 4", [4]), ("after 4", []),
                         ("move 5", [5]), ("after 5", [])]
        w.service.notifier.board_changed.assert_awaited_once_with(w.hunt)


@pytest.mark.asyncio
async def test_collect_carries_on_past_a_failure():
    """One member's move fails, another's raises: the third still moves, and
    the reply names the two that did not."""
    with _World() as w:
        w.results[1] = {"ok": False, "reason": "sheets_error"}
        w.results[4] = RuntimeError("boom")
        result = await sheet_ops.collect_group(w.service, w.hunt, 7)

        assert result["moved"] == ["Done"]
        assert result["failed"] == [{"name": "Hall", "reason": "sheets_error"},
                                    {"name": "Kid", "reason": "error"}]
        assert [what for what, _ in w.log if what.startswith("after")] == ["after 5"]
        assert _held() == []                      # nothing left locked by the raise


@pytest.mark.asyncio
async def test_collect_does_not_report_a_member_that_was_already_there():
    with _World(group_file="PLUMFILE") as w:
        w.results[4] = {"ok": False, "reason": "already_there"}
        result = await sheet_ops.collect_group(w.service, w.hunt, 7)
        assert (result["moved"], result["failed"]) == (["Hall", "Done"], [])


# --- the service methods --------------------------------------------------------

def _service():
    from bot.core.puzzle_service import PuzzleService
    svc = PuzzleService(MagicMock())
    svc.move_block = AsyncMock(return_value={"ok": True, "url": "U", "moved": [1]})
    return svc


def _in(file_id, id=1, shared=True, **kw):
    p = make_puzzle(id=id, **kw)
    p.google_sheet_id, p.google_page_id, p.shared_file = file_id, str(id * 10), shared
    p.on_solved_sheet = False
    return p


@pytest.mark.asyncio
async def test_move_sheet_into_group_moves_into_its_file_and_marks_the_puzzle():
    svc, hunt = _service(), make_hunt()
    plum = make_round(id=7)
    plum.google_sheet_id = "PLUMFILE"
    hall = _in("OWN", shared=False)
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        result = await svc.move_sheet_into_group(hunt, hall, plum)

    assert result["ok"] is True
    svc.move_block.assert_awaited_once_with(hunt, hall, "group", "PLUMFILE", now=None)
    pdb.mark_sheet_moved_once.assert_called_once_with(1)
    assert hall.sheet_moved_once is True


@pytest.mark.asyncio
async def test_a_refused_move_does_not_mark_the_puzzle_as_moved():
    svc, hunt = _service(), make_hunt()
    svc.move_block.return_value = {"ok": False, "reason": "sheets_error"}
    plum = make_round(id=7)
    plum.google_sheet_id = "PLUMFILE"
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        await svc.move_sheet_into_group(hunt, _in("OWN", shared=False), plum)
        pdb.mark_sheet_moved_once.assert_not_called()


@pytest.mark.asyncio
async def test_moving_into_a_group_with_no_file_is_refused():
    svc = _service()
    assert await svc.move_sheet_into_group(make_hunt(), _in("OWN"), make_round(id=7)) == {
        "ok": False, "reason": "no_group_file"}
    svc.move_block.assert_not_awaited()


@pytest.mark.asyncio
async def test_give_own_file_moves_to_a_file_of_its_own_and_marks_it():
    svc, hunt = _service(), make_hunt()
    hall = _in("PLUMFILE")
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb, patch(f"{SERVICE}.TagGroupJsonDb") as gdb:
        gdb.groups_of_file.return_value = [make_round(id=7, target_puzzle_id=100)]
        result = await svc.give_own_file(hunt, hall)

    assert result["ok"] is True
    svc.move_block.assert_awaited_once_with(hunt, hall, "own", now=None)
    pdb.mark_sheet_moved_once.assert_called_once_with(1)


@pytest.mark.asyncio
async def test_a_groups_target_stays_in_its_groups_file():
    svc, hunt = _service(), make_hunt()
    meta = _in("PLUMFILE", id=100)
    with patch(f"{SERVICE}.PuzzleJsonDb"), patch(f"{SERVICE}.TagGroupJsonDb") as gdb:
        gdb.groups_of_file.return_value = [make_round(id=7, target_puzzle_id=100)]
        assert await svc.give_own_file(hunt, meta) == {"ok": False, "reason": "group_target"}
    svc.move_block.assert_not_awaited()


def test_collect_candidates_are_the_members_not_yet_in_the_file():
    svc, hunt = _service(), make_hunt()
    plum = make_round(id=7, target_puzzle_id=100)
    meta = _in("PLUMFILE", id=100, shared=False)
    here = _in("PLUMFILE", id=1)
    own = _in("OWN2", id=2, shared=False)
    solved = _in("OWN3", id=3, shared=False, solved=True)
    mini = _in("OWN2", id=4, shared=False, mini_of=2)
    no_tab = _in("", id=5, shared=False)
    no_tab.google_page_id = ""
    across = _in("", id=6, shared=False)
    across.on_solved_sheet = True
    tab = _in("", id=8, shared=False)            # a tab of the hunt's spreadsheet
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = meta
        pdb.get_all_from_tag_group.return_value = [
            meta, here, own, solved, mini, no_tab, across, tab]

        # Before the group has a file: "its file" is its target's.
        assert [p.id for p in svc.collect_candidates(hunt, plum)] == [2, 3, 8]
        plum.google_sheet_id = "PLUMFILE"
        assert [p.id for p in svc.collect_candidates(hunt, plum)] == [2, 3, 8]


# --- a fold carries sheets ------------------------------------------------------

class _FoldWorld(_World):
    """Spies (group 9, target 100... here Plum Meta stands in as its target)
    folds into Plum (7), which has a file."""

    def __init__(self, dest_file="PLUMFILE"):
        super().__init__(group_file=dest_file)
        self.meta = make_round(id=9, name="Spies", target_puzzle_id=100)
        self.service.fold_sheet_candidates = MagicMock(
            side_effect=lambda hunt, meta, dest, move_placed=False:
            [self.puzzles[p] for p in (1, 4)])

        async def settle(hunt, meta, dest):
            self.log.append(("settle", _held()))
        self.service.settle_folded_group_file = AsyncMock(side_effect=settle)

    def __enter__(self):
        super().__enter__()
        import bot.core.sheet_ops as ops
        ops.TagGroupJsonDb.get_by_attr.side_effect = lambda **kw: {
            7: self.group, 9: self.meta}.get(kw.get("id"))
        return self


@pytest.mark.asyncio
async def test_a_fold_moves_each_candidate_then_settles_under_the_targets_lock():
    with _FoldWorld() as w:
        result = await sheet_ops.fold_sheets(w.service, w.hunt, 9, 7, move_placed=True)

        assert result == {"ok": True, "group": "Plum",
                          "file_url": "https://docs.google.com/spreadsheets/d/PLUMFILE",
                          "moved": ["Hall", "Kid"], "failed": []}
        assert w.log == [("move 1", [1, 2, 3]), ("after 1", []),
                         ("move 4", [4]), ("after 4", []),
                         ("settle", [100])]
        assert w.service.fold_sheet_candidates.call_args.kwargs == {"move_placed": True}
        # Into the DESTINATION's file. Only the folded group's own target may
        # leave a file it anchors (neither of these two is it).
        assert w.service.move_sheet_into_group.await_args.args[2] is w.group
        assert w.moved_with == [{"anchor_ok": False}, {"anchor_ok": False}]
        w.service.notifier.board_changed.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_fold_into_a_group_with_no_file_moves_nothing_and_makes_no_file():
    with _FoldWorld(dest_file="") as w:
        result = await sheet_ops.fold_sheets(w.service, w.hunt, 9, 7)
        assert (result["ok"], result["moved"], result["failed"]) == (True, [], [])
        assert w.log == []
        w.service.ensure_group_file.assert_not_awaited()
        w.service.fold_sheet_candidates.assert_not_called()


@pytest.mark.asyncio
async def test_a_fold_carries_on_past_a_failure_and_still_settles():
    with _FoldWorld() as w:
        w.results[1] = {"ok": False, "reason": "sheets_error"}
        result = await sheet_ops.fold_sheets(w.service, w.hunt, 9, 7)
        assert result["moved"] == ["Kid"]
        assert result["failed"] == [{"name": "Hall", "reason": "sheets_error"}]
        assert w.log[-1] == ("settle", [100])


def test_fold_candidates_default_to_files_of_their_own():
    svc, hunt = _service(), make_hunt()
    spies = make_round(id=9, target_puzzle_id=100)
    plum = make_round(id=7, target_puzzle_id=200)
    plum.google_sheet_id = "PLUMFILE"
    target = _in("OWN100", id=100, shared=False)
    own = _in("OWN2", id=2, shared=False)
    own_solved = _in("OWN3", id=3, shared=False, solved=True)
    placed = _in("OTHERFILE", id=4)                       # in another group's file
    placed_solved = _in("OTHERFILE", id=5, solved=True)
    there = _in("PLUMFILE", id=6)
    mini = _in("OWN2", id=8, shared=False, mini_of=2)
    tab = _in("", id=10, shared=False)                    # a tab of the hunt's spreadsheet
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = target
        pdb.get_all_from_tag_group.return_value = [
            own, own_solved, placed, placed_solved, there, mini, tab]

        assert [p.id for p in svc.fold_sheet_candidates(hunt, spies, plum)] == [2, 3, 100]
        # Asked to move placed tabs too: the unsolved ones elsewhere join them.
        assert [p.id for p in svc.fold_sheet_candidates(
            hunt, spies, plum, move_placed=True)] == [2, 3, 4, 10, 100]
        plum.google_sheet_id = ""
        assert svc.fold_sheet_candidates(hunt, spies, plum, move_placed=True) == []


@pytest.mark.asyncio
async def test_a_folded_group_whose_target_moved_takes_the_destinations_file():
    svc, hunt = _service(), make_hunt()
    svc._settle_group_file_folder = AsyncMock()
    spies = make_round(id=9, target_puzzle_id=100)
    spies.google_sheet_id = "SPIESFILE"
    plum = make_round(id=7)
    plum.google_sheet_id = "PLUMFILE"
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb, patch(f"{SERVICE}.TagGroupJsonDb") as gdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files:
        pdb.get_by_attr.side_effect = lambda **kw: (
            _in("PLUMFILE", id=100) if kw.get("id") == 100 else None)
        gdb.groups_of_file.return_value = []          # nobody names SPIESFILE now

        await svc.settle_folded_group_file(hunt, spies, plum)

        gdb.set_file.assert_called_once_with(9, "PLUMFILE")
        files.drop_group.assert_called_once_with(10, "SPIESFILE")
        svc._settle_group_file_folder.assert_awaited_once_with(hunt, "PLUMFILE")


@pytest.mark.asyncio
async def test_a_folded_group_whose_target_stayed_keeps_its_own_file():
    svc, hunt = _service(), make_hunt()
    spies = make_round(id=9, target_puzzle_id=100)
    spies.google_sheet_id = "SPIESFILE"
    plum = make_round(id=7)
    plum.google_sheet_id = "PLUMFILE"
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb, patch(f"{SERVICE}.TagGroupJsonDb") as gdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files:
        pdb.get_by_attr.return_value = _in("SPIESFILE", id=100)
        await svc.settle_folded_group_file(hunt, spies, plum)
        gdb.set_file.assert_not_called()
        files.drop_group.assert_not_called()


@pytest.mark.asyncio
async def test_a_file_the_folded_group_formed_passes_to_the_next_group_in_it():
    svc, hunt = _service(), make_hunt()
    svc._settle_group_file_folder = AsyncMock()
    spies = make_round(id=9, target_puzzle_id=100)
    spies.google_sheet_id = "SPIESFILE"
    plum = make_round(id=7)
    plum.google_sheet_id = "PLUMFILE"
    with patch(f"{SERVICE}.PuzzleJsonDb") as pdb, patch(f"{SERVICE}.TagGroupJsonDb") as gdb, \
            patch(f"{SERVICE}.SheetFilesDb") as files:
        pdb.get_by_attr.return_value = _in("PLUMFILE", id=100)
        gdb.groups_of_file.return_value = [make_round(id=12)]
        files.row_of.return_value = {"forming_group_id": 9}

        await svc.settle_folded_group_file(hunt, spies, plum)

        files.set_forming_group.assert_called_once_with(10, "SPIESFILE", 12)
        files.drop_group.assert_not_called()


@pytest.mark.asyncio
async def test_a_group_with_no_file_asked_for_its_own_has_one_formed_from_its_targets_tab():
    with _World() as w:                       # Plum has no file
        formed = AsyncMock(return_value={"ok": True, "url": "U", "moved": [100]})
        with patch.object(sheet_ops, "form_group_file", formed):
            result = await sheet_ops.group_own_file(w.service, w.hunt, 7)
        assert result["ok"] is True
        formed.assert_awaited_once_with(w.service, w.hunt, 7)
        w.service.give_group_own_file.assert_not_called()


@pytest.mark.asyncio
async def test_a_file_made_for_a_move_that_fails_is_taken_back_under_the_targets_lock():
    with _World() as w:
        w.results[1] = {"ok": False, "reason": "sheets_error"}

        async def undo(hunt, group):
            w.log.append(("undo", _held()))
            return True
        w.service.undo_group_file = AsyncMock(side_effect=undo)
        result = await sheet_ops.move_into_group(w.service, w.hunt, 1, 7)

        assert (result["ok"], result["reason"]) == (False, "sheets_error")
        assert "file_made" not in result              # "nothing has changed" is true
        assert w.log == [("ensure", [100]), ("move 1", [1, 2, 3]), ("undo", [100])]


@pytest.mark.asyncio
async def test_a_file_that_could_not_be_taken_back_is_reported():
    with _World() as w:
        w.results[1] = {"ok": False, "reason": "sheets_error"}
        w.service.undo_group_file = AsyncMock(return_value=False)
        result = await sheet_ops.move_into_group(w.service, w.hunt, 1, 7)
        assert result["file_made"] is True
        w.service.notifier.board_changed.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_file_the_group_already_had_is_never_taken_back():
    with _World(group_file="PLUMFILE") as w:
        w.results[4] = {"ok": False, "reason": "sheets_error"}
        w.service.undo_group_file = AsyncMock()
        await sheet_ops.move_into_group(w.service, w.hunt, 4, 7)
        w.service.undo_group_file.assert_not_awaited()


# --- one tab at a time into a shared file (review 2026-12-25) ------------------
#
# The automatic moves of a groups hunt are separate background runs, each under
# its OWN puzzle's lock, so nothing stopped two of them copying tabs into one
# file at once and landing in each other's blocks.

def _slow_moves(world, order, ticks=5):
    """Make each move take a few turns of the loop, recording where it starts
    and ends, so two that overlap show as start, start, end, end."""
    async def move(hunt, puzzle, group=None, **kw):
        order.append(("start", puzzle.id))
        for _ in range(ticks):
            await asyncio.sleep(0)
        order.append(("end", puzzle.id))
        return {"ok": True, "url": "U", "moved": [puzzle.id]}
    for name in ("move_sheet_into_group", "follow_first_feed", "give_own_file",
                 "return_sheet_to_ungrouped"):
        setattr(world.service, name, AsyncMock(side_effect=move))


@pytest.mark.asyncio
async def test_two_moves_into_one_file_run_one_after_the_other():
    order = []
    with _World(group_file="PLUMFILE") as w:
        _slow_moves(w, order)
        await asyncio.gather(sheet_ops.follow_channel(w.service, w.hunt, 1, 7),
                             sheet_ops.follow_channel(w.service, w.hunt, 4, 7),
                             sheet_ops.move_into_group(w.service, w.hunt, 5, 7))
    assert [what for what, _ in order] == ["start", "end"] * 3
    assert sorted(pid for what, pid in order if what == "start") == [1, 4, 5]


@pytest.mark.asyncio
async def test_moves_into_files_of_their_own_do_not_wait_for_each_other():
    """The lock is the DESTINATION's: two puzzles each getting a new file share
    nothing, and must not be queued behind one another."""
    order = []
    with _World(group_file="PLUMFILE") as w:
        _slow_moves(w, order)
        await asyncio.gather(sheet_ops.own_file_again(w.service, w.hunt, 1),
                             sheet_ops.own_file_again(w.service, w.hunt, 4))
    assert [what for what, _ in order] == ["start", "start", "end", "end"]


@pytest.mark.asyncio
async def test_puzzles_returning_to_the_hunts_spreadsheet_go_one_at_a_time():
    order = []
    with _World(group_file="PLUMFILE") as w:
        w.hunt.sheet_mode = "groups"
        w.hunt.shared_unassigned_sheet = True
        w.hunt.google_sheet_id = "HUNTSHEET"
        _slow_moves(w, order)
        await asyncio.gather(sheet_ops.return_to_ungrouped(w.service, w.hunt, 1),
                             sheet_ops.return_to_ungrouped(w.service, w.hunt, 4))
    assert [what for what, _ in order] == ["start", "end", "start", "end"]


@pytest.mark.asyncio
async def test_a_run_waiting_for_the_file_holds_no_puzzle_lock():
    """The file's lock is taken FIRST: a puzzle queued behind a long Collect
    stays free for commands until its turn comes."""
    with _World(group_file="PLUMFILE") as w:
        seen = {}

        async def move(hunt, puzzle, group=None, **kw):
            seen["file locked"] = locks._SHEET_FILE_LOCKS["PLUMFILE"].locked()
            seen["puzzles held"] = _held()
            return {"ok": True, "url": "U", "moved": [puzzle.id]}
        w.service.follow_first_feed = AsyncMock(side_effect=move)

        async def after(hunt, puzzle):
            seen["file locked after"] = locks._SHEET_FILE_LOCKS["PLUMFILE"].locked()
        w.service.after_block_move = AsyncMock(side_effect=after)

        async with locks.sheet_file_lock("PLUMFILE"):          # someone else's move
            run = asyncio.ensure_future(sheet_ops.follow_channel(w.service, w.hunt, 4, 7))
            for _ in range(10):
                await asyncio.sleep(0)
            assert _held() == []                               # queued, holding nothing
            w.service.follow_first_feed.assert_not_awaited()
        await run
    assert seen == {"file locked": True, "puzzles held": [4], "file locked after": False}


@pytest.mark.asyncio
async def test_a_group_deleted_while_its_sheets_are_collected_takes_no_more():
    """Collect reads its group once and then works for minutes. Each move
    reads it again: after the group has gone, nothing more goes into its file."""
    with _World(group_file="PLUMFILE") as w:
        async def move(hunt, puzzle, group=None, **kw):
            w.gone = True                  # deleted by someone else, after the first move
            return {"ok": True, "url": "U", "moved": [puzzle.id]}
        w.service.move_sheet_into_group = AsyncMock(side_effect=move)
        w.gone = False
        sheet_ops.TagGroupJsonDb.get_by_attr.side_effect = (
            lambda **kw: None if w.gone else (w.group if kw.get("id") == 7 else None))
        result = await sheet_ops.collect_group(w.service, w.hunt, 7)
    assert w.service.move_sheet_into_group.await_count == 1
    assert result["moved"] == ["Hall"]
    assert result["failed"] == [{"name": "Kid", "reason": "no_group"},
                                {"name": "Done", "reason": "no_group"}]


@pytest.mark.asyncio
async def test_a_group_that_names_another_file_by_now_is_not_moved_into():
    with _World(group_file="PLUMFILE") as w:
        other = make_round(id=7, name="Plum", target_puzzle_id=100)
        other.google_sheet_id = "ELSEWHERE"
        calls = {"n": 0}

        def read(**kw):
            calls["n"] += 1
            return w.group if calls["n"] == 1 else other      # changed after the first read
        sheet_ops.TagGroupJsonDb.get_by_attr.side_effect = read
        result = await sheet_ops.move_into_group(w.service, w.hunt, 1, 7)
    assert result["ok"] is False and result["reason"] == "no_group"
    w.service.move_sheet_into_group.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_move_is_given_the_group_as_it_is_now():
    with _World(group_file="PLUMFILE") as w:
        fresh = make_round(id=7, name="Plum", target_puzzle_id=100)
        fresh.google_sheet_id = "PLUMFILE"
        calls = {"n": 0}

        def read(**kw):
            calls["n"] += 1
            return w.group if calls["n"] == 1 else fresh
        sheet_ops.TagGroupJsonDb.get_by_attr.side_effect = read
        await sheet_ops.move_into_group(w.service, w.hunt, 1, 7)
    assert w.service.move_sheet_into_group.await_args.args[2] is fresh


@pytest.mark.asyncio
async def test_a_groups_file_is_retired_under_its_lock():
    """Retiring may delete the file: it waits for a move into it to finish."""
    with _World(group_file="PLUMFILE") as w:
        seen = []

        async def retire(hunt, file_id):
            seen.append(locks._SHEET_FILE_LOCKS[file_id].locked())
            return "deleted"
        w.service.retire_group_file = AsyncMock(side_effect=retire)
        async with locks.sheet_file_lock("PLUMFILE"):          # a move into it, in flight
            run = asyncio.ensure_future(
                sheet_ops.after_group_deleted(w.service, w.hunt, "PLUMFILE", []))
            for _ in range(10):
                await asyncio.sleep(0)
            w.service.retire_group_file.assert_not_awaited()
        await run
    assert seen == [True]


@pytest.mark.asyncio
async def test_a_file_made_for_a_failed_move_is_taken_back_under_its_lock():
    with _World() as w:
        w.results[1] = {"ok": False, "reason": "sheets_error"}
        seen = []

        async def undo(hunt, group):
            seen.append(locks._SHEET_FILE_LOCKS["PLUMFILE"].locked())
            return True
        w.service.undo_group_file = AsyncMock(side_effect=undo)
        await sheet_ops.move_into_group(w.service, w.hunt, 1, 7)
    assert seen == [True]
