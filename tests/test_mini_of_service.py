"""A mini is whatever `mini_of` (from its subpuzzle tag) says."""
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
        pdb.get_minis.return_value = []
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = make_round(id=77)
        mini = await svc.create_mini(guild, make_hunt(id=10), parent, "Child")
    assert mini.mini_of == 5
    assert mini.mini_group_id == 77


async def test_a_tag_only_mini_is_treated_as_a_mini_by_solve():
    svc, guild = _service()
    mini = make_puzzle(id=9, hunt_id=10, channel_id=9001, mini_of=5)   # column left NULL
    parent = make_puzzle(id=5, hunt_id=10, channel_id=555)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        pdb.get_by_attr.return_value = parent
        await svc.solve(guild, make_hunt(id=10), mini, "ANSWER")
    pdb.get_by_attr.assert_any_call(id=5)


def test_a_puzzle_without_the_tag_is_not_a_mini():
    from bot.core import matching
    from bot.core.puzzle_service import _not_a_mini
    p = make_puzzle(id=9, name="Col", mini_of=None)
    p.add_edge(1, "feeds")
    assert _not_a_mini({"puzzle": p}) is True
    group = make_round(id=1, target_puzzle_id=0)
    # group_count skips a mini: a pending feeder here counts only if p is not one.
    assert matching.group_count(group, [p], {}).pending == 1
    assert [r[0] for r in matching._feeders_rows([group], [p], None)] == ["p:9"]
    # and the same puzzle with mini_of set is skipped by both
    q = make_puzzle(id=8, name="Tag", mini_of=5)
    q.add_edge(1, "feeds")
    assert _not_a_mini({"puzzle": q}) is False
    assert matching.group_count(group, [q], {}).pending == 0
    assert matching._feeders_rows([group], [q], None) == []


async def test_a_failed_thread_takes_the_half_made_mini_back():
    """Review 2026-12-13, finding 4: the tab, the row and the tag are saved before
    Discord is asked for the thread. When that fails the mini is taken back, as
    create_puzzle does when its channel fails, so a retry makes one mini, not two;
    the first mini's hidden group and a hand-set Expect are put back too."""
    import pytest
    svc, guild = _service()
    guild.get_channel.return_value.create_thread = AsyncMock(
        side_effect=discord.HTTPException(MagicMock(status=500), "no threads"))
    svc._shift_hand_set_expected = MagicMock()
    svc._drop_empty_minimeta_group = MagicMock()
    parent = make_puzzle(id=5, name="Parent", hunt_id=10, channel_id=555)
    group = make_round(id=77)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        def commit(p):
            if not p.id:
                p.id = 9
        pdb.commit.side_effect = commit
        pdb.get_minis.return_value = []
        gdb.get_by_attr.side_effect = lambda **kw: group if kw == {"id": 77} else None
        gdb.get_minimeta_group.return_value = group
        with pytest.raises(discord.HTTPException):
            await svc.create_mini(guild, make_hunt(id=10), parent, "Child")
        pdb.tag_puzzle_with_edge.assert_called_once_with(9, 77, "subpuzzle")   # it was saved...
        pdb.delete.assert_called_once_with(9)                                   # ...and taken back
    assert [c.args for c in svc._shift_hand_set_expected.call_args_list] == [
        (group, 1), (group, -1)]
    svc._drop_empty_minimeta_group.assert_called_once_with(5)
    svc.refresh_parent_rollup.assert_not_awaited()


# --- minis of one puzzle have distinct names (user, 2026-12-14) -------------------

def test_mini_name_taken_is_among_one_puzzles_minis_only():
    svc, _guild = _service()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        pdb.get_minis.side_effect = lambda pid: {
            5: [make_puzzle(id=9, name="One", mini_of=5), make_puzzle(id=10, name="Two  Words", mini_of=5)],
            6: [make_puzzle(id=11, name="Three", mini_of=6)],
        }.get(pid, [])
        assert svc.mini_name_taken(5, "One") is True
        assert svc.mini_name_taken(5, "one") is True                 # case is ignored
        assert svc.mini_name_taken(5, " two words ") is True         # so is spacing
        assert svc.mini_name_taken(5, "Three") is False              # another puzzle's mini
        assert svc.mini_name_taken(6, "One") is False
        # A rename: its own name is not a clash, a sibling's is.
        assert svc.mini_name_taken(5, "One", exclude_id=9) is False
        assert svc.mini_name_taken(5, "One", exclude_id=10) is True


async def test_create_mini_refuses_a_name_a_sibling_has_before_anything_is_made():
    import pytest
    svc, guild = _service()
    parent = make_puzzle(id=5, name="Parent", hunt_id=10, channel_id=555)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        pdb.get_minis.return_value = [make_puzzle(id=9, name="One", mini_of=5)]
        with pytest.raises(RuntimeError, match="^mini_exists$"):
            await svc.create_mini(guild, make_hunt(id=10), parent, "ONE")
        pdb.commit.assert_not_called()
        pdb.tag_puzzle_with_edge.assert_not_called()
    guild.get_channel.return_value.create_thread.assert_not_awaited()
