"""Renaming re-renders the pins that show the old name: a puzzle's own pin, a
mini's line in its minimeta's mini list, a group chat's pin and its target's
pin ("The meta channel for <group>"). Both !rename_* and the dashboard go
through these service methods, so the refresh lives here."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_hunt, make_puzzle, make_round


def _svc():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None  # no GoogleSheets cog
    svc = PuzzleService(bot)
    svc.notifier = AsyncMock()  # the board-push decorator awaits it too
    return svc


def _puzzle(id, parent=None):
    p = make_puzzle(id=id, name="Old", channel_id=None)
    p.parent_puzzle_id = parent
    p.tags = []
    return p


@pytest.mark.asyncio
async def test_renaming_a_puzzle_refreshes_its_own_pin():
    svc = _svc()
    puz = _puzzle(70)
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"):
        await svc.rename_puzzle(None, hunt, puz, "New")
    svc.notifier.refresh_info.assert_awaited_once_with(None, hunt, puz)


@pytest.mark.asyncio
async def test_renaming_a_mini_refreshes_its_own_pin_and_its_minimetas():
    svc = _svc()
    mini = _puzzle(71, parent=50)
    minimeta = make_puzzle(id=50, name="Minimeta")
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch.object(svc, "refresh_minimeta", new_callable=AsyncMock):
        pdb.get_by_attr.side_effect = lambda **kw: minimeta if kw == {"id": 50} else None
        await svc.rename_puzzle(None, hunt, mini, "New")
    pinned = [c.args[2] for c in svc.notifier.refresh_info.await_args_list]
    assert pinned == [mini, minimeta]


@pytest.mark.asyncio
async def test_a_failed_pin_refresh_does_not_fail_the_rename():
    svc = _svc()
    svc.notifier.refresh_info.side_effect = RuntimeError("discord down")
    puz = _puzzle(70)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        await svc.rename_puzzle(None, make_hunt(), puz, "New")
    pdb.commit.assert_called_with(puz)
    assert puz.name == "New"


@pytest.mark.asyncio
async def test_renaming_a_targeted_group_refreshes_its_chat_and_target_pins():
    svc = _svc()
    target = make_puzzle(id=7, name="The Meta")
    grp = make_round(id=1, name="Old", target_puzzle_id=7)
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.side_effect = lambda **kw: target if kw == {"id": 7} else None
        await svc.rename_group(None, hunt, grp, "New")
    svc.notifier.refresh_group_info.assert_awaited_once_with(None, hunt, grp)
    svc.notifier.refresh_info.assert_awaited_once_with(None, hunt, target)


@pytest.mark.asyncio
async def test_renaming_a_bare_group_refreshes_only_its_chat_pin():
    svc = _svc()
    grp = make_round(id=1, name="Old", target_puzzle_id=0)
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb"):
        await svc.rename_group(None, hunt, grp, "New")
    svc.notifier.refresh_group_info.assert_awaited_once_with(None, hunt, grp)
    svc.notifier.refresh_info.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_group_chat_refresh_still_refreshes_the_target():
    svc = _svc()
    svc.notifier.refresh_group_info.side_effect = RuntimeError("discord down")
    target = make_puzzle(id=7, name="The Meta")
    grp = make_round(id=1, name="Old", target_puzzle_id=7)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as tdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.side_effect = lambda **kw: target if kw == {"id": 7} else None
        await svc.rename_group(None, make_hunt(), grp, "New")
    tdb.commit.assert_called_with(grp)
    svc.notifier.refresh_info.assert_awaited_once()
