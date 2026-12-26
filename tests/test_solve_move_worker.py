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
from unittest.mock import ANY, AsyncMock, MagicMock, patch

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
    async def move(puzzle, to_solved, index=None, *, repeatable=False, on_landed=None):
        for sheet in puzzle.additional_sheets:
            if not sheet.on_solved_sheet:
                sheet.google_page_id, sheet.on_solved_sheet = extra, True
                on_landed(sheet)
        puzzle.google_page_id, puzzle.on_solved_sheet = main, True
        on_landed(puzzle)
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

        # A move that may be tried again: it cleans up after a failure.
        w.cog.move_tabs_to_side.assert_awaited_once_with(
            kid, True, repeatable=True, on_landed=ANY)
        assert moved is kid
        assert (kid.google_page_id, kid.on_solved_sheet) == ("911", True)
        w.moves.mark_done.assert_called_once_with(77, "ARCHIVE1", "911", NOW)
        w.pdb.commit.assert_called_with(kid)
        w.sdb.commit.assert_called_with(extra)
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

    saved_when_the_main_tab_failed = []

    with _World(kid) as w:
        async def half(puzzle, to_solved, index=None, *, repeatable=False, on_landed=None):
            extra.google_page_id, extra.on_solved_sheet = "922", True     # the extra lands
            on_landed(extra)
            # Saved at once, not after the last tab: a restart from here on must
            # not leave the database naming the extra's deleted original.
            saved_when_the_main_tab_failed.extend(c.args[0] for c in w.sdb.commit.call_args_list)
            raise RuntimeError("quota")                                   # the main tab does not

        w.cog.move_tabs_to_side = AsyncMock(side_effect=half)

        moved = await w.svc.apply_due_solve_move({**ROW, "attempts": 2}, NOW)

        assert moved is kid                      # something moved: its links need refreshing
        assert saved_when_the_main_tab_failed == [extra]
        w.pdb.commit.assert_called_with(kid)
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

    async def main_only(puzzle, to_solved, index=None, **kw):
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

        w.cog.move_tabs_to_side.assert_awaited_once_with(
            kid, True, repeatable=True, on_landed=ANY)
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


# --- the worker cog (bot/cogs/sheet_moves.py) ------------------------------------

from bot.cogs.sheet_moves import SheetMoves  # noqa: E402
from bot.core import locks  # noqa: E402


def _worker(rows, *, apply=None, puzzles_cog=True):
    """The cog over a fake store and a fake service. Returns (cog, service, db,
    seen): *seen* records, per service call, whether the row's puzzle lock was
    held at that moment."""
    seen = {"apply": [], "after": []}
    service = MagicMock()

    async def default_apply(row, now):
        seen["apply"].append((row["puzzle_id"], locks._PUZZLE_LOCKS[row["puzzle_id"]].locked()))
        return SimpleNamespace(id=row["puzzle_id"])

    async def after(puzzle):
        seen["after"].append((puzzle.id, locks._PUZZLE_LOCKS[puzzle.id].locked()))

    service.apply_due_solve_move = AsyncMock(side_effect=apply or default_apply)
    service.after_solve_move = AsyncMock(side_effect=after)
    bot = MagicMock()
    bot.get_cog.side_effect = lambda name: (
        SimpleNamespace(service=service) if name == "Puzzles" and puzzles_cog else None)
    db = MagicMock()
    db.due.return_value = rows
    # The worker reads each row again once it holds the puzzle's lock (as the
    # store would return it: still pending unless a test says otherwise).
    by_id = {row["id"]: {**row, "done_at": None, "cancelled_at": None} for row in rows}
    db.get.side_effect = lambda move_id: by_id.get(move_id)
    db.rows = by_id
    return SheetMoves(bot), service, db, seen


def _rows(*puzzle_ids, kind="solve"):
    return [{**ROW, "id": 70 + n, "puzzle_id": pid, "kind": kind}
            for n, pid in enumerate(puzzle_ids)]


async def test_run_once_works_each_due_row_under_that_puzzles_lock():
    cog, service, db, seen = _worker(_rows(1, 2))
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await cog.run_once(NOW) == 2

    db.due.assert_called_once_with(NOW)
    assert seen["apply"] == [(1, True), (2, True)]        # held while the tabs move
    assert seen["after"] == [(1, False), (2, False)]      # released before the follow-ups


async def test_a_row_that_raises_does_not_stop_the_next():
    async def apply(row, now):
        if row["puzzle_id"] == 1:
            raise RuntimeError("boom")
        return SimpleNamespace(id=row["puzzle_id"])

    cog, service, db, seen = _worker(_rows(1, 2), apply=apply)
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await cog.run_once(NOW) == 2

    assert [c.args[0].id for c in service.after_solve_move.await_args_list] == [2]


async def test_a_failing_follow_up_does_not_stop_the_next_row():
    cog, service, db, seen = _worker(_rows(1, 2))
    service.after_solve_move = AsyncMock(side_effect=[RuntimeError("boom"), None])
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await cog.run_once(NOW) == 2

    assert service.apply_due_solve_move.await_count == 2


async def test_no_follow_up_when_nothing_moved():
    async def apply(row, now):
        return None

    cog, service, db, seen = _worker(_rows(1), apply=apply)
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await cog.run_once(NOW) == 1

    service.after_solve_move.assert_not_awaited()


async def test_an_unknown_kind_is_left_alone():
    cog, service, db, seen = _worker(_rows(1, kind="a_later_kind"))
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await cog.run_once(NOW) == 0

    service.apply_due_solve_move.assert_not_awaited()
    db.mark_done.assert_not_called()
    db.mark_cancelled.assert_not_called()


async def test_nothing_due_makes_no_service_call():
    cog, service, db, seen = _worker([])
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await cog.run_once(NOW) == 0

    service.apply_due_solve_move.assert_not_awaited()


async def test_no_puzzles_cog_is_a_quiet_no_op():
    cog, service, db, seen = _worker(_rows(1), puzzles_cog=False)
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await cog.run_once(NOW) == 0

    db.due.assert_not_called()


async def test_a_store_that_is_down_does_not_raise_out_of_the_tick():
    cog, service, db, seen = _worker(_rows(1))
    db.due.side_effect = RuntimeError("db down")
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db), \
            patch("bot.cogs.sheet_moves.datetime") as dt:
        dt.datetime.now.return_value = NOW
        await cog.tick.coro(cog)                 # the loop body itself


def test_the_file_is_a_loadable_extension():
    import inspect

    import bot.cogs.sheet_moves as module
    assert inspect.iscoroutinefunction(module.setup)


async def test_a_solve_row_cancelled_while_the_worker_waited_is_not_worked():
    """Review of stage 0, fixed 2026-12-25: the due list is read BEFORE the lock
    is taken. An unsolve (which cancels the row) and a new solve (a new row,
    with its own wait) in between must not have the tab carried across early."""
    cog, service, db, seen = _worker(_rows(1, 2))
    db.rows[70]["cancelled_at"] = NOW                     # row of puzzle 1: cancelled since
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        await cog.run_once(NOW)

    assert seen["apply"] == [(2, True)]
    assert seen["after"] == [(2, False)]


async def test_a_solve_row_that_has_gone_is_not_worked():
    cog, service, db, seen = _worker(_rows(1))
    db.rows.clear()
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        await cog.run_once(NOW)
    service.apply_due_solve_move.assert_not_awaited()
    service.after_solve_move.assert_not_awaited()


async def test_open_tabs_are_told_before_the_slow_follow_ups():
    """Hand-test 2026-12-25 (B6): Sheets hops an open browser tab off a deleted
    tab at once, and the extension follows only for a few seconds after."""
    kid, _ = _kid()
    order = []
    with _World(kid) as w, patch(f"{SERVICE}.voice._guild_for_hunt", return_value="GUILD"):
        _linked_world(w, kid)
        w.svc.notifier.sheet_moved = AsyncMock(side_effect=lambda *a: order.append("open tabs"))
        w.svc.refresh_target = AsyncMock(side_effect=lambda *a: order.append("roll-up"))
        w.svc.refresh_header_links = AsyncMock(side_effect=lambda *a: order.append("links"))

        await w.svc.after_solve_move(kid)

    assert order == ["open tabs", "roll-up", "links"]
    w.svc.notifier.sheet_moved.assert_awaited_once_with(w.hunt, [1])
