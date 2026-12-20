"""Subpuzzle stage 2a: a parent's roll-up table is the group roll-up.

A parent's minis are members of the group their `subpuzzle` tag points into (the
visible group targeting the parent, else its hidden Minimeta group), listed first;
refresh_parent_rollup finds that group and renders it through refresh_target.
Mocked store and sheets cog, patched at the service import site.
"""
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from bot.core.puzzle_service import PuzzleService
from bot.store.hunt_data import HuntData
from bot.store.rollup_data import RollupData
from tests.conftest import make_puzzle, make_round


def _hunt():
    h = HuntData()
    h.id = 10
    h.google_sheet_id = "SHEET1"
    h.solved_sheet_id = "ARCH1"
    h.sheet_mode = "tabs"
    return h


def _svc():
    gsheet = MagicMock()
    gsheet.render_contribution = AsyncMock()
    gsheet.move_puzzle_to_solved_sheet = AsyncMock()
    gsheet.restore_puzzle_from_solved_sheet = AsyncMock()
    gsheet.mark_solved_in_place = AsyncMock()
    gsheet.mark_unsolved_in_place = AsyncMock()
    gsheet.stamp_rollup_metadata = AsyncMock(return_value=(None, None))
    bot = MagicMock()
    bot.get_cog.return_value = gsheet
    return PuzzleService(bot), gsheet


@contextmanager
def _patched():
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.HuntJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tdb, \
         patch("bot.core.puzzle_service.RollupsJsonDb") as rudb:
        rudb.get_by_attr.return_value = None
        yield pdb, tdb, rudb


class TestMembers:
    @pytest.mark.asyncio
    async def test_members_are_minis_first_then_the_rest(self):
        svc, _ = _svc()
        group = make_round(id=3, target_puzzle_id=5)
        m1 = make_puzzle(id=20, name="M1", mini_of=5, mini_group_id=3)
        m2 = make_puzzle(id=21, name="M2", mini_of=5, mini_group_id=3)
        f1 = make_puzzle(id=2, name="F1")
        f1.tag_edges = {3: {"feeds"}}
        t = make_puzzle(id=5, name="T")
        t.tag_edges = {3: {"target"}}
        with _patched() as (pdb, _t, _r):
            pdb.get_subpuzzle_members.return_value = [m1, m2]
            pdb.get_all_from_tag_group.return_value = [f1, t]
            members = await svc.select_rollup_members(
                group, RollupData(hunt_id=10, tag_group_id=3, source_mode="round"))
            assert [p.id for p in members] == [20, 21, 2]
            pdb.get_subpuzzle_members.assert_called_with(3)

            f1.tag_edges = {3: {"none"}}
            members = await svc.select_rollup_members(
                group, RollupData(hunt_id=10, tag_group_id=3, source_mode="explicit"))
            assert [p.id for p in members] == [20, 21, 2]

    @pytest.mark.asyncio
    async def test_a_mini_that_is_also_a_member_appears_once(self):
        svc, _ = _svc()
        group = make_round(id=3, target_puzzle_id=5)
        m1 = make_puzzle(id=20, name="M1", mini_of=5, mini_group_id=3)
        m1.tag_edges = {3: {"feeds"}}
        f1 = make_puzzle(id=2, name="F1")
        f1.tag_edges = {3: {"feeds"}}
        with _patched() as (pdb, _t, _r):
            pdb.get_subpuzzle_members.return_value = [m1]
            pdb.get_all_from_tag_group.return_value = [f1, m1]
            members = await svc.select_rollup_members(
                group, RollupData(hunt_id=10, tag_group_id=3, source_mode="round"))
        assert [p.id for p in members] == [20, 2]

    @pytest.mark.asyncio
    async def test_a_foreign_mini_with_a_legacy_tag_here_is_not_a_member(self):
        # A mini's answers go only in its own target's roll-up (user, 2026-12-12):
        # a mini of another parent holding a legacy feeds tag into this group is
        # dropped from the non-mini half, as the table hides it.
        svc, _ = _svc()
        group = make_round(id=3, target_puzzle_id=5)
        m1 = make_puzzle(id=20, name="M1", mini_of=5, mini_group_id=3)
        f1 = make_puzzle(id=2, name="F1")
        f1.tag_edges = {3: {"feeds"}}
        x = make_puzzle(id=40, name="X", mini_of=99, mini_group_id=77)
        x.tag_edges = {3: {"feeds"}}
        with _patched() as (pdb, _t, _r):
            pdb.get_subpuzzle_members.return_value = [m1]
            pdb.get_all_from_tag_group.return_value = [f1, x]
            members = await svc.select_rollup_members(
                group, RollupData(hunt_id=10, tag_group_id=3, source_mode="round"))
        assert [p.id for p in members] == [20, 2]


class TestRefreshParentRollup:
    @pytest.mark.asyncio
    async def test_refresh_parent_rollup_uses_the_visible_group_when_there_is_one(self):
        svc, _ = _svc()
        svc.refresh_target = AsyncMock()
        hunt = _hunt()
        parent = make_puzzle(id=5, name="P")
        visible = make_round(id=3, target_puzzle_id=5)
        hidden = make_round(id=4, target_puzzle_id=5, category_id=None)

        with _patched() as (_p, tdb, _r):
            tdb.get_by_attr.return_value = visible
            tdb.get_minimeta_group.return_value = hidden
            await svc.refresh_parent_rollup(hunt, parent)
            tdb.get_by_attr.assert_called_once_with(target_puzzle_id=5)
            tdb.get_minimeta_group.assert_not_called()
        assert svc.refresh_target.await_args_list == [call(hunt, visible)]

        svc.refresh_target.reset_mock()
        with _patched() as (_p, tdb, _r):
            tdb.get_by_attr.return_value = None
            tdb.get_minimeta_group.return_value = hidden
            await svc.refresh_parent_rollup(hunt, parent)
            tdb.get_minimeta_group.assert_called_once_with(5)
        assert svc.refresh_target.await_args_list == [call(hunt, hidden)]

        svc.refresh_target.reset_mock()
        with _patched() as (_p, tdb, _r):
            tdb.get_by_attr.return_value = None
            tdb.get_minimeta_group.return_value = None
            await svc.refresh_parent_rollup(hunt, parent)
        svc.refresh_target.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_refresh_failure_propagates(self):
        svc, _ = _svc()
        svc.refresh_target = AsyncMock(side_effect=RuntimeError("sheets down"))
        with _patched() as (_p, tdb, _r):
            tdb.get_by_attr.return_value = make_round(id=3, target_puzzle_id=5)
            with pytest.raises(RuntimeError, match="sheets down"):
                await svc.refresh_parent_rollup(_hunt(), make_puzzle(id=5))

    @pytest.mark.asyncio
    async def test_solving_a_mini_refreshes_its_parents_group_rollup(self):
        svc, _ = _svc()
        svc.refresh_target = AsyncMock()
        hunt = _hunt()
        mini = make_puzzle(id=10, mini_of=5, mini_group_id=4, tags=[])
        parent = make_puzzle(id=5, puzzle_type="Minimeta")
        hidden = make_round(id=4, target_puzzle_id=5, category_id=None)
        with _patched() as (pdb, tdb, _r):
            pdb.get_by_attr.return_value = parent
            tdb.get_by_attr.return_value = None
            tdb.get_minimeta_group.return_value = hidden
            await svc.solve(None, hunt, mini, "ANS")
        assert svc.refresh_target.await_args_list == [call(hunt, hidden)]
        assert not hasattr(svc, "refresh_minimeta")


class TestAnswersPanel:
    """GET /api/rollups/<id>/answers is the roll-up of the group's target, so it
    lists the minis tagged into the group, as the sheet table does (user ruling,
    2026-12-12: a mini's answers go only in its own target's roll-up)."""

    @pytest.mark.asyncio
    async def test_the_answers_panel_lists_the_minis_as_the_table_does(self):
        from tests.conftest import make_web_app, start_patches, stop_patches

        svc, _ = _svc()
        cog = MagicMock()
        cog.service = svc
        group = make_round(id=3, target_puzzle_id=5)
        m1 = make_puzzle(id=20, name="M1", solved=True, solution="ALPHA", mini_of=5, mini_group_id=3)
        m2 = make_puzzle(id=21, name="M2", mini_of=5, mini_group_id=3)
        f1 = make_puzzle(id=2, name="F1", solved=True, solution="FA")
        f1.tag_edges = {3: {"feeds"}}
        t = make_puzzle(id=5, name="T")
        t.tag_edges = {3: {"target"}}

        app = make_web_app("api", cog=cog)
        patches = [
            patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
            patch("bot.web.api.data.get_hunt_for_tag_group", AsyncMock(return_value={"id": 10})),
            patch("bot.web.api.resolve_membership", AsyncMock(return_value=({}, {}))),
            patch("bot.web.api.data.get_guilds_map", AsyncMock(return_value={})),
            patch("bot.web.api.hunt_visible", return_value=True),
            patch("bot.web.api.puzzles_cog", return_value=cog),
            patch("bot.store.TagGroupJsonDb.get_by_attr", return_value=group),
            patch("bot.store.RollupsJsonDb.get_by_attr", return_value=None),
        ]
        start_patches(patches)
        try:
            with _patched() as (pdb, _t, _r):
                pdb.get_subpuzzle_members.return_value = [m1, m2]
                pdb.get_all_from_tag_group.return_value = [f1, t]
                resp = await app.test_client().get("/api/rollups/3/answers")
                body = await resp.get_json()
                table = await svc.select_rollup_members(
                    group, RollupData(tag_group_id=3, source_mode="round"))
        finally:
            stop_patches(patches)

        assert resp.status_code == 200
        # M2 is unsolved: its solution is shown as for any unsolved member.
        assert body == {"mode": "round", "answers": [
            {"name": "M1", "solution": "ALPHA"},
            {"name": "M2", "solution": None},
            {"name": "F1", "solution": "FA"},
        ]}
        assert [p.id for p in table] == [20, 21, 2]
