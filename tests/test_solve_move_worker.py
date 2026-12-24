"""Doing a delayed solve move (sheet engine stage 0).

PuzzleService.apply_due_solve_move carries a solved puzzle's tabs to the solved
spreadsheet when its sheet_moves row is due; after_solve_move then refreshes
everything that links to the tab. bot/cogs/sheet_moves.py is the worker that
calls both, the first under the puzzle's lock.

Hunt 10: spreadsheets "SHEET1" (live) and "ARCHIVE1" (solved). Puzzle Kid
(id 1, page "111") with one extra sheet (page "222").
"""
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle

SERVICE = "bot.core.puzzle_service"
NOW = datetime.datetime(2026, 12, 24, 14, 15)
ROW = {"id": 77, "hunt_id": 10, "puzzle_id": 1, "kind": "solve",
       "from_sheet_id": "SHEET1", "from_page_id": "111", "due_at": NOW, "attempts": 0}


def _kid(solved=True, extra_across=False):
    kid = make_puzzle(id=1, name="Kid", solved=solved, solution="ANSWER")
    kid.google_page_id = "111"
    kid.on_solved_sheet = False
    extra = AdditionalSheetData(id=222, puzzle_id=1, puzzle_name="Notes",
                                google_page_id="922" if extra_across else "222",
                                on_solved_sheet=extra_across)
    kid.additional_sheets = [extra]
    return kid, extra


def _lands(main="911", extra="922"):
    """move_tabs_to_side as the real one behaves: each tab not yet across gets
    its new page id and flag, extras first."""
    async def move(puzzle, to_solved, index=None):
        for sheet in puzzle.additional_sheets:
            if not sheet.on_solved_sheet:
                sheet.google_page_id, sheet.on_solved_sheet = extra, True
        puzzle.google_page_id, puzzle.on_solved_sheet = main, True
        return True
    return AsyncMock(side_effect=move)


class _World:
    """The service over mocked DAOs and a mocked Sheets cog."""

    def __init__(self, puzzle, hunt=None):
        from bot.core.puzzle_service import PuzzleService

        self.hunt = hunt if hunt is not None else make_hunt()
        self.puzzle = puzzle
        self.cog = MagicMock()
        self.cog.move_tabs_to_side = _lands()
        bot = MagicMock()
        bot.get_cog.return_value = self.cog
        self.svc = PuzzleService(bot)
        self.svc.notifier = MagicMock(board_changed=AsyncMock(), refresh_info=AsyncMock())
        self._patchers = [patch(f"{SERVICE}.{n}") for n in
                          ("PuzzleJsonDb", "HuntJsonDb", "TagGroupJsonDb", "SheetsJsonDb",
                           "SheetMovesDb")]

    def __enter__(self):
        self.pdb, self.hdb, self.gdb, self.sdb, self.moves = [p.start() for p in self._patchers]
        self.pdb.get_by_attr.side_effect = lambda **kw: self.puzzle
        self.hdb.get_by_attr.side_effect = lambda **kw: self.hunt
        self.pdb.get_minis.return_value = []
        self.gdb.get_by_attr.return_value = None
        self.gdb.get_minimeta_group.return_value = None
        return self

    def __exit__(self, *exc):
        for p in self._patchers:
            p.stop()


# --- apply_due_solve_move ------------------------------------------------------

async def test_a_due_move_carries_the_tabs_and_closes_the_row():
    kid, extra = _kid()
    with _World(kid) as w:
        moved = await w.svc.apply_due_solve_move(ROW, NOW)

        w.cog.move_tabs_to_side.assert_awaited_once_with(kid, True)
        assert moved is kid
        assert (kid.google_page_id, kid.on_solved_sheet) == ("911", True)
        w.moves.mark_done.assert_called_once_with(77, "ARCHIVE1", "911", NOW)
        w.pdb.commit.assert_called_once_with(kid)
        w.sdb.commit.assert_called_once_with(extra)
        w.moves.retry_at.assert_not_called()
        w.moves.mark_cancelled.assert_not_called()


@pytest.mark.parametrize("why", ["puzzle_gone", "hunt_gone", "hunt_archived", "unsolved",
                                 "no_solved_sheet", "own_file", "a_mini", "no_tab"])
async def test_a_move_that_no_longer_applies_is_cancelled_without_touching_sheets(why):
    kid, _ = _kid(solved=(why != "unsolved"))
    hunt = make_hunt(archived=(why == "hunt_archived"),
                     solved_sheet_id="" if why == "no_solved_sheet" else "ARCHIVE1")
    if why == "own_file":
        kid.google_sheet_id = "KIDFILE"
    if why == "a_mini":
        kid.mini_of = 5
    if why == "no_tab":
        kid.google_page_id = ""
    with _World(kid, hunt) as w:
        if why == "puzzle_gone":
            w.pdb.get_by_attr.side_effect = lambda **kw: None
        if why == "hunt_gone":
            w.hdb.get_by_attr.side_effect = lambda **kw: None

        assert await w.svc.apply_due_solve_move(ROW, NOW) is None

        w.cog.move_tabs_to_side.assert_not_awaited()
        w.moves.mark_cancelled.assert_called_once_with(77, NOW)
        w.moves.mark_done.assert_not_called()
        w.pdb.commit.assert_not_called()


async def test_already_across_is_closed_as_done_with_no_sheets_call():
    kid, _ = _kid(extra_across=True)
    kid.google_page_id, kid.on_solved_sheet = "911", True
    with _World(kid) as w:
        assert await w.svc.apply_due_solve_move(ROW, NOW) is None

        w.cog.move_tabs_to_side.assert_not_awaited()
        w.moves.mark_done.assert_called_once_with(77, "ARCHIVE1", "911", NOW)


async def test_a_failed_move_saves_what_landed_and_backs_off():
    kid, extra = _kid()

    async def half(puzzle, to_solved, index=None):
        extra.google_page_id, extra.on_solved_sheet = "922", True     # the extra lands
        raise RuntimeError("quota")                                   # the main tab does not

    with _World(kid) as w:
        w.cog.move_tabs_to_side = AsyncMock(side_effect=half)

        moved = await w.svc.apply_due_solve_move({**ROW, "attempts": 2}, NOW)

        assert moved is kid                      # something moved: its links need refreshing
        w.sdb.commit.assert_called_once_with(extra)
        w.pdb.commit.assert_called_once_with(kid)
        w.moves.retry_at.assert_called_once_with(77, NOW + datetime.timedelta(minutes=15))
        w.moves.mark_done.assert_not_called()


async def test_a_failed_move_where_nothing_landed_backs_off_and_reports_nothing_moved():
    kid, _ = _kid()
    with _World(kid) as w:
        w.cog.move_tabs_to_side = AsyncMock(side_effect=RuntimeError("quota"))

        assert await w.svc.apply_due_solve_move(ROW, NOW) is None

        w.moves.retry_at.assert_called_once_with(77, NOW + datetime.timedelta(minutes=5))
        w.moves.mark_done.assert_not_called()


async def test_an_extra_left_behind_keeps_the_row_open():
    """move_tabs_to_side logs and skips an extra whose tab would not move; the
    main tab still crosses. The row stays pending so the extra is tried again."""
    kid, extra = _kid()

    async def main_only(puzzle, to_solved, index=None):
        puzzle.google_page_id, puzzle.on_solved_sheet = "911", True
        return True

    with _World(kid) as w:
        w.cog.move_tabs_to_side = AsyncMock(side_effect=main_only)

        assert await w.svc.apply_due_solve_move(ROW, NOW) is kid

        w.moves.retry_at.assert_called_once_with(77, NOW + datetime.timedelta(minutes=5))
        w.moves.mark_done.assert_not_called()


async def test_the_next_attempt_finishes_a_half_done_move():
    kid, extra = _kid(extra_across=True)         # the extra crossed last time
    with _World(kid) as w:
        assert await w.svc.apply_due_solve_move({**ROW, "attempts": 1}, NOW) is kid

        w.cog.move_tabs_to_side.assert_awaited_once_with(kid, True)
        assert extra.google_page_id == "922"     # not moved a second time
        w.moves.mark_done.assert_called_once_with(77, "ARCHIVE1", "911", NOW)


async def test_a_move_that_keeps_failing_is_given_up():
    kid, _ = _kid()
    with _World(kid) as w:
        w.cog.move_tabs_to_side = AsyncMock(side_effect=RuntimeError("tab gone"))

        assert await w.svc.apply_due_solve_move({**ROW, "attempts": 11}, NOW) is None

        w.moves.mark_cancelled.assert_called_once_with(77, NOW)
        w.moves.retry_at.assert_not_called()


async def test_no_sheets_cog_backs_off_and_moves_nothing():
    kid, _ = _kid()
    with _World(kid) as w:
        w.svc.bot.get_cog.return_value = None

        assert await w.svc.apply_due_solve_move(ROW, NOW) is None

        w.moves.retry_at.assert_called_once_with(77, NOW + datetime.timedelta(minutes=5))


async def test_a_store_failure_never_escapes():
    kid, _ = _kid()
    with _World(kid) as w:
        w.moves.mark_done.side_effect = RuntimeError("db down")

        assert await w.svc.apply_due_solve_move(ROW, NOW) is kid     # the tabs did move


# --- after_solve_move ----------------------------------------------------------

def _linked_world(w, kid):
    """Kid feeds target group 5, is the target of group 6 (feeder Pip, id 2), and
    has two minis."""
    kid.tags = [5]
    target_group = SimpleNamespace(id=5, target_puzzle_id=100)
    own_group = SimpleNamespace(id=6, target_puzzle_id=1)
    pip = make_puzzle(id=2, name="Pip")
    pip.has_edge = lambda gid, edge: (gid, edge) == (6, "feeds")
    w.gdb.get_by_attr.side_effect = lambda **kw: (
        target_group if kw.get("id") == 5 else own_group if kw.get("target_puzzle_id") == 1 else None)
    w.gdb.get_minimeta_group.return_value = SimpleNamespace(id=9)
    w.pdb.get_all_from_tag_group.return_value = [kid, pip]
    w.svc.refresh_target = AsyncMock()
    w.svc.refresh_parent_rollup = AsyncMock()
    w.svc.refresh_header_links = AsyncMock()
    w.svc.schedule_minis_side = MagicMock()
    w.svc.schedule_given_matching = MagicMock()
    return target_group, pip


async def test_after_a_move_the_minis_and_links_follow():
    kid, _ = _kid()
    with _World(kid) as w, patch(f"{SERVICE}.voice._guild_for_hunt", return_value="GUILD"):
        target_group, pip = _linked_world(w, kid)

        await w.svc.after_solve_move(kid)

        w.svc.schedule_minis_side.assert_called_once_with(w.hunt, 1)
        w.svc.refresh_target.assert_awaited_once_with(w.hunt, target_group)
        w.svc.refresh_header_links.assert_awaited_once_with(w.hunt, [pip])
        w.svc.notifier.board_changed.assert_awaited_once_with(w.hunt)
        w.svc.notifier.refresh_info.assert_awaited_once_with("GUILD", w.hunt, kid)
        w.svc.refresh_parent_rollup.assert_not_awaited()         # Kid is nobody's mini


async def test_one_failing_follow_up_does_not_stop_the_others():
    kid, _ = _kid()
    with _World(kid) as w, patch(f"{SERVICE}.voice._guild_for_hunt", return_value="GUILD"):
        _linked_world(w, kid)
        w.svc.refresh_target = AsyncMock(side_effect=RuntimeError("quota"))
        w.svc.refresh_header_links = AsyncMock(side_effect=RuntimeError("quota"))

        await w.svc.after_solve_move(kid)

        w.svc.notifier.board_changed.assert_awaited_once()
        w.svc.notifier.refresh_info.assert_awaited_once()
        w.svc.schedule_minis_side.assert_called_once()


async def test_after_a_move_with_the_hunt_gone_does_nothing_and_does_not_raise():
    kid, _ = _kid()
    with _World(kid) as w:
        w.hdb.get_by_attr.side_effect = lambda **kw: None
        await w.svc.after_solve_move(kid)
        w.svc.notifier.board_changed.assert_not_awaited()
