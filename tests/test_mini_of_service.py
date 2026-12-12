"""Stage 2a: a mini is whatever `mini_of` (from its subpuzzle tag) says, not the
`parent_puzzle_id` column."""
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from tests.conftest import make_hunt, make_puzzle, make_round


def _service():
    from bot.core.puzzle_service import PuzzleService
    guild = MagicMock()
    thread = MagicMock(spec=discord.Thread)
    thread.id = 9001
    thread.name = "child"
    channel = MagicMock()
    channel.create_thread = AsyncMock(return_value=thread)
    guild.get_channel.return_value = channel
    guild.get_channel_or_thread.return_value = None
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.refresh_parent_rollup = AsyncMock()
    svc.refresh_header_links = AsyncMock()
    return svc, guild


async def test_create_mini_returns_a_puzzle_that_knows_its_parent():
    svc, guild = _service()
    parent = make_puzzle(id=5, name="Parent", hunt_id=10, channel_id=555)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        def commit(p):
            if not p.id:
                p.id = 9
        pdb.commit.side_effect = commit
        pdb.get_children.return_value = []
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = make_round(id=77)
        mini = await svc.create_mini(guild, make_hunt(id=10), parent, "Child")
    assert mini.mini_of == 5
    assert mini.mini_group_id == 77
    assert mini.parent_puzzle_id == 5


async def test_a_tag_only_mini_is_treated_as_a_mini_by_solve():
    svc, guild = _service()
    mini = make_puzzle(id=9, hunt_id=10, channel_id=9001, mini_of=5,
                       parent_puzzle_id=None)
    parent = make_puzzle(id=5, hunt_id=10, channel_id=555)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        pdb.get_by_attr.return_value = parent
        await svc.solve(guild, make_hunt(id=10), mini, "ANSWER")
    pdb.get_by_attr.assert_any_call(id=5)


def test_a_column_only_puzzle_is_not_a_mini():
    from bot.core import matching
    from bot.core.puzzle_service import _not_a_mini
    p = make_puzzle(id=9, name="Col", parent_puzzle_id=5, mini_of=None)
    p.add_edge(1, "feeds")
    assert _not_a_mini({"puzzle": p}) is True
    group = make_round(id=1, target_puzzle_id=0)
    # group_count skips a mini: a pending feeder here counts only if p is not one.
    assert matching.group_count(group, [p], {}).pending == 1
    assert [r[0] for r in matching._feeders_rows([group], [p], None)] == ["p:9"]
    # and the same puzzle with mini_of set is skipped by both
    q = make_puzzle(id=8, name="Tag", parent_puzzle_id=None, mini_of=5)
    q.add_edge(1, "feeds")
    assert _not_a_mini({"puzzle": q}) is False
    assert matching.group_count(group, [q], {}).pending == 0
    assert matching._feeders_rows([group], [q], None) == []
