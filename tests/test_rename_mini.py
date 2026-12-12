"""Renaming a mini-puzzle: its Discord thread follows the new name and its
minimeta's roll-up table is re-rendered (the mini's row lives there, on the group
its hidden subpuzzle tag points into, which the refresh of its visible tags never
reaches)."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_hunt, make_puzzle


class _FakeThread:
    def __init__(self, name, id=222, category=None):
        self.name = name
        self.id = id
        self.category = category  # a real Thread reports its parent's category


class _FakeTextChannel:
    def __init__(self, name, id):
        self.name = name
        self.id = id


class _FakeCategory:
    def __init__(self, channels):
        self.text_channels = channels
        self.channels = channels


class _ThreadOnlyGuild:
    """Like discord.Guild: get_channel never returns a thread."""

    def __init__(self, thread):
        self._thread = thread

    def get_channel(self, _cid):
        return None

    def get_channel_or_thread(self, cid):
        return self._thread if self._thread is not None and cid == self._thread.id else None


def _svc():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None  # no GoogleSheets cog
    return PuzzleService(bot)


def _mini(**kw):
    mini = make_puzzle(id=71, name="Old Mini", channel_id=222, **kw)
    mini.mini_of = 50
    mini.tags = []
    mini.channel_name = "old-mini"
    return mini


@pytest.mark.asyncio
async def test_renaming_a_mini_renames_its_thread():
    thread = _FakeThread("old-mini")
    svc = _svc()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch.object(svc, "refresh_parent_rollup", new_callable=AsyncMock), \
         patch.object(svc, "safe_rename", new_callable=AsyncMock) as safe_rename:
        await svc.rename_puzzle(_ThreadOnlyGuild(thread), make_hunt(), _mini(), "New Mini")
    safe_rename.assert_awaited_once_with(thread, "new-mini")


@pytest.mark.asyncio
async def test_mini_thread_name_is_not_checked_against_the_categorys_channels():
    # Threads don't share a namespace with the category's text channels: a
    # channel already called #new-mini must neither raise a clash nor add -2.
    category = _FakeCategory([_FakeTextChannel("new-mini", 999)])
    thread = _FakeThread("old-mini", category=category)
    mini = _mini()
    svc = _svc()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch.object(svc, "refresh_parent_rollup", new_callable=AsyncMock), \
         patch.object(svc, "safe_rename", new_callable=AsyncMock) as safe_rename:
        await svc.rename_puzzle(_ThreadOnlyGuild(thread), make_hunt(), mini, "New Mini",
                                on_channel_clash="ask")
    safe_rename.assert_awaited_once_with(thread, "new-mini")
    assert mini.channel_name == "new-mini"


@pytest.mark.asyncio
async def test_renaming_a_mini_refreshes_its_minimetas_rollup():
    minimeta = make_puzzle(id=50, name="The Minimeta")
    svc = _svc()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch.object(svc, "refresh_parent_rollup", new_callable=AsyncMock) as refresh, \
         patch.object(svc, "safe_rename", new_callable=AsyncMock):
        pdb.get_by_attr.side_effect = lambda **kw: minimeta if kw == {"id": 50} else None
        hunt = make_hunt()
        await svc.rename_puzzle(_ThreadOnlyGuild(_FakeThread("old-mini")), hunt, _mini(), "New Mini")
    refresh.assert_awaited_once_with(hunt, minimeta)


@pytest.mark.asyncio
async def test_a_failed_minimeta_refresh_does_not_fail_the_rename():
    minimeta = make_puzzle(id=50, name="The Minimeta")
    mini = _mini()
    svc = _svc()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch.object(svc, "refresh_parent_rollup", new_callable=AsyncMock,
                      side_effect=RuntimeError("sheets down")), \
         patch.object(svc, "safe_rename", new_callable=AsyncMock):
        pdb.get_by_attr.side_effect = lambda **kw: minimeta if kw == {"id": 50} else None
        await svc.rename_puzzle(_ThreadOnlyGuild(_FakeThread("old-mini")), make_hunt(), mini, "New Mini")
    pdb.commit.assert_called_with(mini)
    assert mini.name == "New Mini"


@pytest.mark.asyncio
async def test_renaming_an_ordinary_puzzle_does_not_touch_any_minimeta():
    puz = make_puzzle(id=70, name="Plain", channel_id=None)
    puz.mini_of = None
    puz.tags = []
    svc = _svc()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch.object(svc, "refresh_parent_rollup", new_callable=AsyncMock) as refresh:
        await svc.rename_puzzle(None, make_hunt(), puz, "Plainer")
    refresh.assert_not_awaited()
