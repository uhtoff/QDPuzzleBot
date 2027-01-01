"""Channels moved one after another keep to their side of the solved line while
the bot's cache is still behind (tests/fake_guild.py: `lag`).

discord.py works a single move out from that cache and renumbers the whole
server with it, so the channel moved just before went back to its old number.
"""
import asyncio

import pytest

from bot.core import category_layout as layout
from bot.core.discord_channels import SOLVE_DIVIDER
from tests.conftest import make_cog
from tests.fake_guild import World

LAG = 0.02


def _world():
    """Plum's category: two open puzzles, then the line. Four more puzzles in
    General, two of them solved."""
    w = World()
    w.plum = w.group(1, "Plum")
    home = next(c for c in w.guild.categories if c.name == "Plum")
    w.aa, w.bb = (w.puzzle(n, name, home, {1: "feeds"}) for n, name in ((11, "aa"), (12, "bb")))
    w.strays = [w.puzzle(n, name, w.general, {}) for n, name in
                ((21, "open1"), (22, "done1"), (23, "open2"), (24, "done2"))]
    for stray in w.strays:
        stray.solved = stray.name.startswith("done")
    w.guild.lag = LAG
    return w


def _channel(w, puzzle):
    return w.guild.get_channel(puzzle.channel_id)


async def test_puzzles_moved_to_a_group_one_by_one():
    """What deleting a group, or taking in a category, does in a loop."""
    w = _world()
    with w.patched():
        for p in w.strays:
            assert await layout.move_channel_to_owner(
                w.guild, w.plum, w.group_rows, _channel(w, p), p.solved)
        await w.settle()
    assert w.names_in("Plum") == ["plum-general", "plum", "aa", "bb", "open1", "open2",
                                  SOLVE_DIVIDER, "done1", "done2"]


async def test_puzzles_moved_by_several_people_at_once():
    w = _world()
    with w.patched():
        await asyncio.gather(*(layout.move_channel_to_owner(
            w.guild, w.plum, w.group_rows, _channel(w, p), p.solved) for p in w.strays))
        await w.settle()
    assert w.names_in("Plum") == ["plum-general", "plum", "aa", "bb", "open1", "open2",
                                  SOLVE_DIVIDER, "done1", "done2"]


async def test_two_solves_and_a_reopening_close_together():
    w = _world()
    cog = make_cog(hunt=w.hunt)
    with w.patched():
        for p in w.strays[:2]:
            await layout.move_channel_to_owner(
                w.guild, w.plum, w.group_rows, _channel(w, p), p.solved)
        cog._owner_for_channel = lambda channel: (None, None)
        await asyncio.gather(
            cog._apply_solved_move(w.guild, _channel(w, w.aa)),
            cog._apply_solved_move(w.guild, _channel(w, w.bb)),
            cog._apply_unsolved_move(w.guild, _channel(w, w.strays[1])))
        await w.settle()
    # The newest solve is directly under the line.
    assert w.names_in("Plum") == ["plum-general", "plum", "open1", "done1",
                                  SOLVE_DIVIDER, "bb", "aa"]


async def test_a_split_then_a_merge_keep_every_order(monkeypatch):
    w = _world()
    with w.patched():
        for p in w.strays:
            await layout.move_channel_to_owner(
                w.guild, w.plum, w.group_rows, _channel(w, p), p.solved)
        await layout.split_group(w.guild, w.plum, w.group_rows)
        await w.settle()
        solved = layout.solved_category_name("Plum")
        assert w.names_in("Plum") == ["plum-general", "plum", "aa", "bb", "open1", "open2"]
        assert w.names_in(solved) == ["done1", "done2"]
        # An overflow category folds back in, its channels still in order.
        more = w.guild.category("Plum (2)")
        for number, name in ((31, "cc"), (32, "dd"), (33, "ee")):
            w.puzzle(number, name, more, {1: "feeds"})
        w.group_rows.commit(w.group_rows.make_row(1, more.id, "unsolved", 1))
        monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 11)     # no room to un-split
        await layout.consolidate(w.guild, 1, w.group_rows)
        await w.settle()
    assert more not in w.guild.categories
    assert w.names_in("Plum") == ["plum-general", "plum", "aa", "bb", "open1", "open2",
                                  "cc", "dd", "ee"]


@pytest.mark.parametrize("where,names", [
    (layout.TOP, ["bb", "plum-general", "plum", "aa", SOLVE_DIVIDER]),
    (layout.ABOVE_LINE, ["plum-general", "plum", "aa", "bb", SOLVE_DIVIDER]),
    (layout.BELOW_LINE, ["plum-general", "plum", "aa", SOLVE_DIVIDER, "bb"]),
    (layout.END, ["plum-general", "plum", "aa", SOLVE_DIVIDER, "bb"])])
async def test_where_a_channel_goes(where, names):
    w = _world()
    home = next(c for c in w.guild.categories if c.name == "Plum")
    with w.patched():
        async with layout.layout_lock:
            await layout.place_channel(w.guild, home, _channel(w, w.bb), where, reason="test")
        # Seen by the time the lock is free: no settling first.
        assert w.names_in("Plum") == names
