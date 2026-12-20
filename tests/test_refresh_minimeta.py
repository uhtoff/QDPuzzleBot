"""M8 Phase 3: a minimeta's mini-puzzles render onto the minimeta's OWN sheet via
the rollup engine. Since subpuzzle stage 2a that is the group roll-up of the group
the minis are tagged into (here the parent's hidden Minimeta group), reached by
refresh_parent_rollup and tracked on that group's rollups row.

Mirrors test_refresh_meta.py's mocking style (present-but-mocked GoogleSheets cog).
"""
from contextlib import contextmanager
from unittest.mock import ANY, AsyncMock, MagicMock, patch

import pytest

from bot.core.puzzle_service import PuzzleService
from bot.store.hunt_data import HuntData
from tests.conftest import make_puzzle, make_round


def _hunt():
    h = HuntData()
    h.id = 10
    h.google_sheet_id = "SHEET1"
    h.solved_sheet_id = "ARCH1"
    h.sheet_mode = "tabs"
    return h


def _svc_with_sheets():
    gsheet = MagicMock()
    gsheet.render_contribution = AsyncMock()
    gsheet.move_puzzle_to_solved_sheet = AsyncMock()
    gsheet.restore_puzzle_from_solved_sheet = AsyncMock()
    gsheet.mark_solved_in_place = AsyncMock()
    gsheet.mark_unsolved_in_place = AsyncMock()
    gsheet.stamp_rollup_metadata = AsyncMock(return_value=(None, None))
    gsheet.compute_insert_index = AsyncMock(return_value=0)
    bot = MagicMock()
    bot.get_cog.return_value = gsheet
    return PuzzleService(bot), gsheet


_HIDDEN = make_round(id=4, target_puzzle_id=3, category_id=None)


@contextmanager
def _patched(rollup_existing=None, minimeta=None):
    """The minimeta (id 3) is no visible group's target: its table is on its hidden
    group _HIDDEN. With *minimeta* given, the render path's target lookup finds it."""
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.puzzle_service.RollupsJsonDb") as rudb, \
         patch("bot.core.puzzle_service.EvidenceJsonDb") as edb:
        rudb.get_by_attr.return_value = rollup_existing
        rdb.get_by_attr.return_value = None
        rdb.get_minimeta_group.return_value = _HIDDEN
        edb.get_all.return_value = []
        pdb.get_all_from_tag_group.return_value = []
        if minimeta is not None:
            pdb.get_by_attr.return_value = minimeta
        yield pdb, hdb, rdb, rudb


class TestRefreshMinimeta:
    @pytest.mark.asyncio
    async def test_renders_minis_onto_minimeta_sheet(self):
        svc, gsheet = _svc_with_sheets()
        minimeta = make_puzzle(id=3, puzzle_type="Minimeta")
        minis = [
            make_puzzle(id=10, name="Mini A", mini_of=3),
            make_puzzle(id=11, name="Mini B", mini_of=3, solved=True, solution="X"),
        ]
        with _patched(minimeta=minimeta) as (pdb, _h, _r, _ru):
            pdb.get_subpuzzle_members.return_value = minis
            await svc.refresh_parent_rollup(_hunt(), minimeta)
        gsheet.render_contribution.assert_awaited_once_with(
            minimeta, _HIDDEN.id, minis, evidence=[], link_for=ANY)

    @pytest.mark.asyncio
    async def test_creates_group_keyed_rollup_record(self):
        svc, _gsheet = _svc_with_sheets()
        minimeta = make_puzzle(id=3, puzzle_type="Minimeta")
        with _patched(minimeta=minimeta) as (pdb, _h, _r, rudb):
            pdb.get_subpuzzle_members.return_value = []
            await svc.refresh_parent_rollup(_hunt(), minimeta)
        rudb.get_by_attr.assert_called_with(tag_group_id=_HIDDEN.id)
        committed = rudb.commit.call_args[0][0]
        assert committed.tag_group_id == _HIDDEN.id  # the hidden group's row
        assert committed.target_puzzle_id is None    # never puzzle-keyed now
        assert committed.hunt_id == 10
        assert committed.last_ok == 1
        assert committed.last_error is None

    @pytest.mark.asyncio
    async def test_badges_failure_and_reraises(self):
        svc, gsheet = _svc_with_sheets()
        gsheet.render_contribution.side_effect = RuntimeError("sheets down")
        minimeta = make_puzzle(id=3, puzzle_type="Minimeta")
        with _patched(minimeta=minimeta) as (pdb, _h, _r, rudb):
            pdb.get_subpuzzle_members.return_value = []
            with pytest.raises(RuntimeError, match="sheets down"):
                await svc.refresh_parent_rollup(_hunt(), minimeta)
        committed = rudb.commit.call_args[0][0]
        assert committed.last_ok == 0
        assert "sheets down" in committed.last_error

    @pytest.mark.asyncio
    async def test_noop_without_sheets_cog(self):
        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)
        minimeta = make_puzzle(id=3, puzzle_type="Minimeta")
        with _patched(minimeta=minimeta) as (pdb, _h, _r, rudb):
            await svc.refresh_parent_rollup(_hunt(), minimeta)
        rudb.commit.assert_not_called()


class TestSolveUnsolveTriggerMinimetaRollup:
    @pytest.mark.asyncio
    async def test_mini_solve_refreshes_parent(self):
        svc, _gsheet = _svc_with_sheets()
        mini = make_puzzle(id=10, mini_of=3, tags=[])
        parent = make_puzzle(id=3, puzzle_type="Minimeta")
        svc.refresh_parent_rollup = AsyncMock()
        with _patched() as (pdb, _h, _r, _ru):
            pdb.get_by_attr.return_value = parent
            await svc.solve(None, _hunt(), mini, "ANS")
        svc.refresh_parent_rollup.assert_awaited_once()
        assert svc.refresh_parent_rollup.call_args[0][1] is parent

    @pytest.mark.asyncio
    async def test_regular_solve_does_not_refresh_a_parent_rollup(self):
        svc, _gsheet = _svc_with_sheets()
        puzzle = make_puzzle(id=1, tags=[])      # no mini_of
        svc.refresh_parent_rollup = AsyncMock()
        with _patched() as (pdb, _h, _r, _ru):
            await svc.solve(None, _hunt(), puzzle, "ANS")
        svc.refresh_parent_rollup.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_mini_unsolve_refreshes_parent(self):
        svc, _gsheet = _svc_with_sheets()
        mini = make_puzzle(id=10, mini_of=3, tags=[], solved=True, solution="X")
        parent = make_puzzle(id=3, puzzle_type="Minimeta")
        svc.refresh_parent_rollup = AsyncMock()
        with _patched() as (pdb, _h, _r, _ru):
            pdb.get_by_attr.return_value = parent
            await svc.unsolve(None, _hunt(), mini)
        svc.refresh_parent_rollup.assert_awaited_once()
        assert svc.refresh_parent_rollup.call_args[0][1] is parent


class TestMinimetaLinks:
    @pytest.mark.asyncio
    async def test_link_for_points_each_mini_at_its_own_sheet(self):
        svc, gsheet = _svc_with_sheets()
        minimeta = make_puzzle(id=3, puzzle_type="Minimeta")
        live = make_puzzle(id=2, name="Live")
        live.google_page_id = 11
        live.on_solved_sheet = False
        done = make_puzzle(id=3, name="Done")
        done.google_page_id = 22
        done.on_solved_sheet = True
        with _patched(minimeta=minimeta) as (pdb, _h, _r, _ru):
            pdb.get_subpuzzle_members.return_value = [live, done]
            await svc.refresh_parent_rollup(_hunt(), minimeta)
        link_for = gsheet.render_contribution.await_args.kwargs["link_for"]
        assert link_for(live) == "https://docs.google.com/spreadsheets/d/SHEET1/edit#gid=11"
        assert link_for(done) == "https://docs.google.com/spreadsheets/d/ARCH1/edit#gid=22"
