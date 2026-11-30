"""Unit tests for the target demote/promote helpers extracted from convert_*."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.puzzle_service import PuzzleService
from tests.conftest import make_hunt, make_puzzle, make_round


def _svc():
    svc = PuzzleService.__new__(PuzzleService)
    svc.notifier = MagicMock()
    return svc


@pytest.mark.asyncio
async def test_demote_tab_skips_without_own_table():
    svc = _svc()
    hunt = make_hunt(id=1)
    puzzle = make_puzzle(id=5)
    puzzle.google_page_id = 77
    cog = MagicMock()
    cog.demote_tab_to_puzzle = AsyncMock()
    svc._gsheet_cog = MagicMock(return_value=cog)
    svc._has_contribution_table = AsyncMock(return_value=False)
    await svc._demote_tab_if_promoted(hunt, puzzle)
    cog.demote_tab_to_puzzle.assert_not_awaited()


@pytest.mark.asyncio
async def test_clear_target_status_commits_then_refreshes():
    svc = _svc()
    puzzle = make_puzzle(id=5)
    puzzle.is_target = True
    order = MagicMock()
    svc._refresh_channel_glyph = AsyncMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    svc.notifier.refresh_info = AsyncMock(
        side_effect=lambda *a, **k: order.refresh_info())
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as db:
        db.commit.side_effect = lambda *a, **k: order.commit()
        await svc._clear_target_status("g", make_hunt(id=1), puzzle, [3])
    assert puzzle.is_target is False
    assert [c[0] for c in order.method_calls] == ["commit", "refresh_info"]
    svc._refresh_host_target_glyphs.assert_awaited_once_with("g", svc._refresh_host_target_glyphs.await_args.args[1], [3])


@pytest.mark.asyncio
async def test_make_target_in_place_adds_target_edge_and_promotes_tab():
    svc = _svc()
    hunt = make_hunt(id=1)
    puzzle = make_puzzle(id=5)
    group = make_round(id=9, target_puzzle_id=0)
    cog = MagicMock()
    cog.promote_tab_to_group = AsyncMock()
    svc._gsheet_cog = MagicMock(return_value=cog)
    svc._header_links = MagicMock(return_value={})
    svc._header_links_kw = MagicMock(return_value={})
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as db:
        await svc._make_target_in_place(hunt, puzzle, group)
    assert puzzle.is_target is True
    db.commit.assert_called_once_with(puzzle)
    db.tag_puzzle_with_edge.assert_called_once_with(5, 9, "target")
    cog.promote_tab_to_group.assert_awaited_once()


@pytest.mark.asyncio
async def test_attach_target_re_edges_before_render():
    from bot.core.errors import SheetRefreshError
    svc = _svc()
    hunt = make_hunt(id=1)
    puzzle = make_puzzle(id=5)
    group = make_round(id=9, target_puzzle_id=0)
    order = []

    async def re_edge(*a, **k):
        order.append(("re_edge", group.target_puzzle_id, k))
        return "flipped"

    async def render(*a, **k):
        order.append(("render",))
        raise SheetRefreshError("sheet down")

    svc.bulk_re_edge = AsyncMock(side_effect=re_edge)
    svc.set_source_mode = AsyncMock(side_effect=render)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as db:
        with pytest.raises(SheetRefreshError):
            await svc._attach_target(hunt, group, puzzle, "Metapuzzle")
    assert group.target_puzzle_id == 5
    db.commit.assert_called_once_with(group)
    assert [o[0] for o in order] == ["re_edge", "render"]
    assert order[0][1] == 5
    # gained_target (A4) defaults off: only a promote passes it.
    assert order[0][2] == {"refresh": False, "gained_target": False}
