"""Tests for the !rebuild bang command's orchestration (M5).

The command is thin (the real work is PuzzleService.refresh_meta, tested in
test_refresh_meta.py); these lock its branching: targeted-in-a-meta-channel vs
hunt-wide, meta-only selection, and ok/fail aggregation in the summary.
"""
import types
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles import Puzzles
from tests.conftest import make_round


def _cog(hunt, service):
    cog = Puzzles.__new__(Puzzles)
    cog.get_hunt = lambda ctx: hunt
    cog.service = service
    return cog


def _ctx(category=None):
    return types.SimpleNamespace(
        channel=types.SimpleNamespace(id=1234, category=category),
        send=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_hunt_wide_rebuilds_only_metas():
    hunt = types.SimpleNamespace(id=10)
    service = MagicMock(refresh_target=AsyncMock(),
                        refresh_parent_rollups=AsyncMock(return_value=([], [])))
    cog = _cog(hunt, service)
    ctx = _ctx(category=None)
    metas = [make_round(id=1, target_puzzle_id=100), make_round(id=2, target_puzzle_id=101)]
    non_meta = make_round(id=3, target_puzzle_id=0)
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as rdb:
        rdb.get_by_chat_channel.return_value = None   # not a group's chat
        rdb.get_all.return_value = metas + [non_meta]
        await Puzzles.rebuild.callback(cog, ctx)
    assert service.refresh_target.await_count == 2  # the non-meta round is skipped
    assert "Rebuilt 2" in ctx.send.call_args[0][0]


@pytest.mark.asyncio
async def test_targeted_when_in_a_meta_category():
    hunt = types.SimpleNamespace(id=10)
    service = MagicMock(refresh_target=AsyncMock())
    cog = _cog(hunt, service)
    ctx = _ctx(category=types.SimpleNamespace(id=999))
    target = make_round(id=5, target_puzzle_id=50, category_id=999)
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as rdb:
        rdb.get_by_chat_channel.return_value = None   # not a group's chat
        rdb.get_by_attr.return_value = target
        await Puzzles.rebuild.callback(cog, ctx)
    rdb.get_all.assert_not_called()
    assert service.refresh_target.await_count == 1


@pytest.mark.asyncio
async def test_summary_reports_failures():
    hunt = types.SimpleNamespace(id=10)
    service = MagicMock(refresh_target=AsyncMock(side_effect=[None, RuntimeError("down")]),
                        refresh_parent_rollups=AsyncMock(return_value=([], [])))
    cog = _cog(hunt, service)
    ctx = _ctx(category=None)
    metas = [make_round(id=1, target_puzzle_id=100, group_code="AAA"),
             make_round(id=2, target_puzzle_id=101, group_code="BBB")]
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as rdb:
        rdb.get_by_chat_channel.return_value = None   # not a group's chat
        rdb.get_all.return_value = metas
        await Puzzles.rebuild.callback(cog, ctx)
    msg = ctx.send.call_args[0][0]
    assert "Rebuilt 1" in msg
    assert "1 still failing" in msg
    assert "BBB" in msg


# --- F3: hunt-wide !rebuild reaches an unpromoted parent's table -------------

def _real_service():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None
    return PuzzleService(bot)


def _parent_and_others():
    from tests.conftest import make_puzzle
    parent = make_puzzle(id=7, name="Parent")
    parent.is_minimeta = True                       # minis on its hidden group
    promoted = make_puzzle(id=8, name="Promoted", is_target=True)
    promoted.is_minimeta = True                     # table is its visible group's
    plain = make_puzzle(id=9, name="Plain")
    return parent, [parent, promoted, plain]


@pytest.mark.asyncio
async def test_hunt_wide_rebuild_also_refreshes_an_unpromoted_parent():
    hunt = types.SimpleNamespace(id=10)
    service = _real_service()
    service.refresh_target = AsyncMock()
    service.refresh_parent_rollup = AsyncMock()
    cog = _cog(hunt, service)
    ctx = _ctx(category=None)
    meta = make_round(id=1, target_puzzle_id=100)
    parent, puzzles = _parent_and_others()
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as rdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        rdb.get_by_chat_channel.return_value = None   # not a group's chat
        rdb.get_all.return_value = [meta]
        pdb.get_all_from_hunt.return_value = puzzles
        await Puzzles.rebuild.callback(cog, ctx)
    service.refresh_target.assert_awaited_once_with(hunt, meta)
    service.refresh_parent_rollup.assert_awaited_once_with(hunt, parent)
    pdb.get_all_from_hunt.assert_called_once_with(10)
    assert "Rebuilt 2" in ctx.send.call_args[0][0]


@pytest.mark.asyncio
async def test_a_failed_parent_refresh_is_reported_and_the_groups_still_run():
    hunt = types.SimpleNamespace(id=10)
    service = _real_service()
    service.refresh_target = AsyncMock()
    service.refresh_parent_rollup = AsyncMock(side_effect=RuntimeError("down"))
    cog = _cog(hunt, service)
    ctx = _ctx(category=None)
    metas = [make_round(id=1, target_puzzle_id=100, group_code="AAA"),
             make_round(id=2, target_puzzle_id=101, group_code="BBB")]
    parent, puzzles = _parent_and_others()
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as rdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        rdb.get_by_chat_channel.return_value = None   # not a group's chat
        rdb.get_all.return_value = metas
        pdb.get_all_from_hunt.return_value = puzzles
        await Puzzles.rebuild.callback(cog, ctx)
    assert service.refresh_target.await_count == 2
    service.refresh_parent_rollup.assert_awaited_once_with(hunt, parent)
    msg = ctx.send.call_args[0][0]
    assert "Rebuilt 2" in msg
    assert "1 still failing" in msg
    assert "Parent" in msg


@pytest.mark.asyncio
async def test_a_hunt_with_only_an_unpromoted_parent_rebuilds_its_table():
    hunt = types.SimpleNamespace(id=10)
    service = _real_service()
    service.refresh_target = AsyncMock()
    service.refresh_parent_rollup = AsyncMock()
    cog = _cog(hunt, service)
    ctx = _ctx(category=None)
    parent, puzzles = _parent_and_others()
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as rdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        rdb.get_by_chat_channel.return_value = None   # not a group's chat
        rdb.get_all.return_value = []
        pdb.get_all_from_hunt.return_value = puzzles
        await Puzzles.rebuild.callback(cog, ctx)
    service.refresh_parent_rollup.assert_awaited_once_with(hunt, parent)
    assert "Rebuilt 1" in ctx.send.call_args[0][0]


@pytest.mark.asyncio
async def test_targeted_rebuild_does_not_touch_parents():
    hunt = types.SimpleNamespace(id=10)
    service = _real_service()
    service.refresh_target = AsyncMock()
    service.refresh_parent_rollup = AsyncMock()
    cog = _cog(hunt, service)
    ctx = _ctx(category=types.SimpleNamespace(id=999))
    target = make_round(id=5, target_puzzle_id=50, category_id=999)
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as rdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        rdb.get_by_chat_channel.return_value = None   # not a group's chat
        rdb.get_by_attr.return_value = target
        await Puzzles.rebuild.callback(cog, ctx)
    service.refresh_parent_rollup.assert_not_awaited()
    pdb.get_all_from_hunt.assert_not_called()
