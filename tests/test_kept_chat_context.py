"""A targeted group's kept general chat is the GROUP's channel, not its target's.

Once a group has both a target and a kept general chat (make_group_target,
2026-11-28), cog_before_invoke must not resolve the chat as the target: a
`!solve` or `!convert_to_metapuzzle` typed in the round's chat used to act on
the meta (seen live, 2026-11-29). Pattern follows tests/test_group_channel_type.py.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_cog, make_ctx, make_puzzle, make_round

CATEGORY_ID = 4242
CHAT_ID = 50
TARGET_CHANNEL_ID = 77


def _text_ctx(channel_id):
    ctx = MagicMock()
    ctx.channel = MagicMock()            # not a Thread
    ctx.channel.id = channel_id
    ctx.channel.category.id = CATEGORY_ID
    ctx.guild.id = 1
    ctx.message.id = 999
    return ctx


def _resolve(channel_id, *, target_puzzle_id=9):
    """Run the real cog_before_invoke for a channel resolving as 'Group' via its
    category, in a Metapuzzle group whose target is puzzle 9 (channel 77)."""
    from bot.cogs.puzzles import Puzzles

    group = make_round(id=1, category_id=CATEGORY_ID, target_puzzle_id=target_puzzle_id)
    group.type = "Metapuzzle"
    group.chat_channel_id = CHAT_ID
    target = make_puzzle(id=9, name="The Meta", channel_id=TARGET_CHANNEL_ID, is_target=True)
    bot = MagicMock(); bot.get_cog.return_value = None
    cog = Puzzles(bot)
    with patch("bot.cogs.puzzles.GuildSettingsDb") as GuildDb, \
         patch("bot.cogs.puzzles.PuzzleJsonDb") as PuzDb, \
         patch("bot.cogs.puzzles.HuntJsonDb") as HuntDb, \
         patch("bot.cogs.puzzles.TagGroupJsonDb") as RoundDb:
        GuildDb.get.return_value = MagicMock()
        GuildDb.get_channel_type.side_effect = \
            lambda cid: "Group" if cid == CATEGORY_ID else None
        HuntDb.get_by_attr.return_value = MagicMock()
        PuzDb.get_by_attr.side_effect = lambda **kw: target if kw.get("id") == 9 else None
        RoundDb.get_by_chat_channel.side_effect = \
            lambda cid: group if cid == CHAT_ID else None
        RoundDb.get_by_attr.side_effect = \
            lambda **kw: group if kw.get("category_id") == CATEGORY_ID else None
        asyncio.run(cog.cog_before_invoke(_text_ctx(channel_id)))
    return cog.environment[999], group, target


def test_kept_chat_of_targeted_group_has_no_puzzle():
    env, group, _target = _resolve(CHAT_ID)
    assert env["puzzle"] is None
    assert env["tag_group"] is group
    assert env["channel_type"] == "Metapuzzle"


def test_targets_own_channel_in_group_branch_resolves_the_target():
    env, group, target = _resolve(TARGET_CHANNEL_ID)
    assert env["puzzle"] is target
    assert env["tag_group"] is group


def test_plain_group_chat_still_has_no_puzzle():
    env, group, _ = _resolve(CHAT_ID, target_puzzle_id=0)
    assert env["puzzle"] is None and env["tag_group"] is group


# --- commands that run in the kept chat ----------------------------------------


def _kept_chat_cog(group):
    cog = make_cog(puzzle=None)
    cog.get_tag_group = lambda ctx: group
    cog.get_channel_type = lambda ctx: group.type
    return cog


@pytest.mark.asyncio
async def test_info_in_kept_chat_posts_the_group_welcome():
    from bot.cogs.puzzles import Puzzles
    group = make_round(id=1, target_puzzle_id=9); group.type = "Metapuzzle"
    cog = _kept_chat_cog(group)
    cog.send_initial_group_channel_messages = AsyncMock()
    cog.send_initial_metapuzzle_channel_messages = AsyncMock()
    await Puzzles.info.callback(cog, make_ctx())
    cog.send_initial_group_channel_messages.assert_awaited_once()
    cog.send_initial_metapuzzle_channel_messages.assert_not_awaited()


@pytest.mark.asyncio
async def test_info_in_targets_channel_still_posts_the_meta_welcome():
    from bot.cogs.puzzles import Puzzles
    group = make_round(id=1, target_puzzle_id=9); group.type = "Metapuzzle"
    cog = _kept_chat_cog(group)
    cog.get_puzzle = lambda ctx: make_puzzle(id=9, is_target=True)
    cog.send_initial_group_channel_messages = AsyncMock()
    cog.send_initial_metapuzzle_channel_messages = AsyncMock()
    await Puzzles.info.callback(cog, make_ctx())
    cog.send_initial_metapuzzle_channel_messages.assert_awaited_once()
    cog.send_initial_group_channel_messages.assert_not_awaited()


def test_rename_group_resolves_from_kept_chat():
    group = make_round(id=1, target_puzzle_id=9); group.type = "Capstone"
    cog = _kept_chat_cog(group)
    assert cog._resolve_group_for_rename(make_ctx()) is group


@pytest.mark.asyncio
async def test_convert_to_metapuzzle_in_kept_chat_does_not_convert_the_target():
    from bot.cogs.puzzles import Puzzles
    group = make_round(id=1, target_puzzle_id=9); group.type = "Capstone"
    cog = _kept_chat_cog(group)
    cog.service.convert_to_type = AsyncMock()
    cog.service.convert_tag_group_type = AsyncMock()
    ctx = make_ctx()
    ctx.channel.send = AsyncMock()
    await Puzzles.convert_to_metapuzzle.callback(cog, ctx)
    cog.service.convert_to_type.assert_not_awaited()
    cog.service.convert_tag_group_type.assert_not_awaited()
