"""Task 5 (stage 4c): coalesced Meta Matching refresh and its service-level triggers."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.puzzle_service import PuzzleService
from tests.conftest import make_hunt, make_puzzle, make_round
from tests.test_convert_service import _make_cog_convert, _run_convert
from tests.test_create_service import _service_with_sheets, _svc_hunt


def _svc():
    bot = MagicMock()
    bot.get_cog.return_value = None
    return PuzzleService(bot)


# ---- coalescing ----

async def test_ten_calls_during_a_running_refresh_coalesce_to_two():
    svc = _svc()
    svc.MATCHING_RERUN_DELAY = 0  # the trailing delay has its own test
    hunt = make_hunt()
    gate = asyncio.Event()
    started = asyncio.Event()
    calls = []

    async def refresh(h):
        calls.append(h)
        started.set()
        if len(calls) == 1:
            await gate.wait()

    svc.refresh_matching_tab = AsyncMock(side_effect=refresh)
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = hunt
        tasks = [asyncio.create_task(svc.refresh_matching_tab_safe(hunt))]
        await started.wait()
        tasks += [asyncio.create_task(svc.refresh_matching_tab_safe(hunt)) for _ in range(9)]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(*tasks)
    assert svc.refresh_matching_tab.await_count == 2


async def test_failed_first_refresh_still_runs_the_queued_one_and_state_resets():
    svc = _svc()
    svc.MATCHING_RERUN_DELAY = 0  # the trailing delay has its own test
    hunt = make_hunt()
    gate = asyncio.Event()
    started = asyncio.Event()
    n = 0

    async def refresh(h):
        nonlocal n
        n += 1
        if n == 1:
            started.set()
            await gate.wait()
            raise RuntimeError("boom")

    svc.refresh_matching_tab = AsyncMock(side_effect=refresh)
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = hunt
        first = asyncio.create_task(svc.refresh_matching_tab_safe(hunt))
        await started.wait()
        second = asyncio.create_task(svc.refresh_matching_tab_safe(hunt))
        await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(first, second)
        assert svc.refresh_matching_tab.await_count == 2
        await svc.refresh_matching_tab_safe(hunt)  # state reset: runs again
    assert svc.refresh_matching_tab.await_count == 3


async def test_refresh_reloads_the_hunt():
    svc = _svc()
    stale, fresh = make_hunt(), make_hunt()
    svc.refresh_matching_tab = AsyncMock()
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = fresh
        await svc.refresh_matching_tab_safe(stale)
    svc.refresh_matching_tab.assert_awaited_once_with(fresh)


# ---- triggers ----

def _patched(svc):
    svc.refresh_matching_tab_safe = AsyncMock()
    return svc.refresh_matching_tab_safe


async def test_set_expected_feeding_answers_triggers():
    svc = _svc()
    safe = _patched(svc)
    g = make_round(id=7, target_puzzle_id=100)
    g.type = "Metapuzzle"
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        pdb.get_all_from_hunt.return_value = []
        await svc.set_expected_feeding_answers(make_hunt(), g, 6, confirmed=False)
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_create_group_triggers():
    svc, _ = _service_with_sheets()
    safe = _patched(svc)
    guild = MagicMock()
    guild.channels = []
    ref_cat = MagicMock(id=1, position=0)
    guild.categories = [ref_cat]
    new_cat = MagicMock(id=2, channels=[])
    ref_cat.clone = AsyncMock(return_value=new_cat)
    new_cat.edit = AsyncMock()
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=333), True))):
        rdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        rdb.generate_uid.return_value = "GRP001"
        await svc.create_tag_group(guild, _svc_hunt(), "New Group", notifier=notifier,
                                   meta_puzzle_name=False, round_type="Group")
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_delete_round_triggers():
    svc, _ = _service_with_sheets()
    safe = _patched(svc)
    guild = MagicMock()
    guild.categories = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.category_layout.delete_group_categories",
               AsyncMock(return_value=True)):
        pdb.get_all_from_tag_group.return_value = []
        await svc.delete_round(guild, _svc_hunt(), make_round(id=5, category_id=999))
    await asyncio.sleep(0)
    safe.assert_awaited()


async def test_rename_group_triggers():
    svc = _svc()
    safe = _patched(svc)
    grp = make_round(id=1, name="Old", target_puzzle_id=7)
    with patch("bot.core.puzzle_service.TagGroupJsonDb"):
        await svc.rename_group(None, make_hunt(), grp, "New")
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_change_group_type_triggers():
    cog = _make_cog_convert()
    safe = _patched(cog.service)
    await _run_convert(cog, make_puzzle(id=7), "Metapuzzle")
    await asyncio.sleep(0)
    safe.assert_awaited_once()


def _notifier():
    n = MagicMock()
    n.board_changed = AsyncMock()
    n.welcome = AsyncMock()
    n.refresh_info = AsyncMock()
    return n


@pytest.mark.parametrize("is_target,expected", [(True, 1), (False, 1)])
async def test_solve_triggers_for_targets_and_feeders(is_target, expected):
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot, notifier=_notifier())
    safe = _patched(svc)
    puzzle = make_puzzle(id=1, hunt_id=10, is_target=is_target)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb:
        rdb.get_by_attr.return_value = None
        await svc.solve(guild=MagicMock(), hunt=make_hunt(), puzzle=puzzle, solution="ANSWER")
    await asyncio.sleep(0)
    assert safe.await_count == expected


@pytest.mark.parametrize("is_target,expected", [(True, 1), (False, 1)])
async def test_unsolve_triggers_for_targets_and_feeders(is_target, expected):
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot, notifier=_notifier())
    safe = _patched(svc)
    puzzle = make_puzzle(id=1, hunt_id=10, solved=True, is_target=is_target)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb:
        rdb.get_by_attr.return_value = None
        await svc.unsolve(guild=MagicMock(), hunt=make_hunt(), puzzle=puzzle)
    await asyncio.sleep(0)
    assert safe.await_count == expected


async def test_convert_to_puzzle_triggers():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.safe_rename = AsyncMock()
    svc._refresh_channel_glyph = AsyncMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    svc.notifier = _notifier()
    svc.feeders_orphaned_by_convert = MagicMock(return_value=[])
    safe = _patched(svc)
    meta = make_puzzle(id=1, is_target=True, channel_id=901, tags=[])
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
        pdb.commit.side_effect = lambda p: None
        tgdb.get_by_attr.return_value = None
        await svc.convert_to_puzzle(None, make_hunt(), meta)
    await asyncio.sleep(0)
    safe.assert_awaited_once()
