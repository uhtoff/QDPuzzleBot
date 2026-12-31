"""!convert_to_puzzle ends the group, and its general chat goes with it (user,
2026-12-31): the command asks first when there is a chat to lose, and says so
when people have posted in it."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.locks import _PUZZLE_LOCKS
from tests.conftest import make_cog, make_ctx, make_hunt, make_puzzle, make_round

PID, GID, CHAT_ID = 7, 5, 321


async def _run(*, answer=True, used=False, chat=True, owner_after=None, service=None):
    """The command typed in Plum's channel, Plum being the target of Orchard.
    *owner_after*: whose target Plum is once the question is answered."""
    from bot.cogs.puzzles import Puzzles

    plum = make_puzzle(id=PID, name="Plum", is_target=True)
    group = make_round(id=GID, name="Orchard", target_puzzle_id=PID)
    group.chat_channel_id = CHAT_ID if chat else 0
    cog = make_cog(puzzle=plum, hunt=make_hunt())
    cog.info, cog.set_channel_type = AsyncMock(), MagicMock()
    cog.service.group_chat_used = AsyncMock(return_value=used)
    cog.service.convert_to_puzzle = service or AsyncMock()
    ctx = make_ctx()
    ctx.interaction = None
    ctx.guild.get_channel.side_effect = lambda cid: MagicMock(id=cid) if cid == CHAT_ID else None
    owner, held = [group], []

    class _View:
        def __init__(self, author_id, *, confirm_label):
            assert (author_id, confirm_label) == (ctx.author.id, "Convert to puzzle")

        async def wait(self):
            held.append(PID in _PUZZLE_LOCKS and _PUZZLE_LOCKS[PID].locked())
            self.value = answer
            if owner_after is not None:
                owner[0] = owner_after

    rdb, pdb = MagicMock(), MagicMock()
    rdb.get_by_attr.side_effect = lambda **kw: owner[0]
    pdb.get_by_attr.side_effect = lambda **kw: plum
    pdb.get_all_from_tag_group.return_value = []
    with patch("bot.cogs.puzzles.PuzzleJsonDb", pdb), patch("bot.store.PuzzleJsonDb", pdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), patch("bot.store.TagGroupJsonDb", rdb), \
         patch("bot.cogs.puzzles.ConfirmView", _View):
        await asyncio.wait_for(Puzzles.convert_to_puzzle.callback(cog, ctx), timeout=5)
    return cog.service.convert_to_puzzle, [c.args[0] for c in ctx.send.await_args_list], held


@pytest.mark.parametrize("used", [True, False])
async def test_it_asks_and_mentions_posts_only_when_there_are_some(used):
    converted, texts, held = await _run(used=used)
    assert "its general chat (and chat history) is deleted" in texts[0]
    assert ("People have posted" in texts[0]) is used
    assert held == [False]          # a waiting question holds up nobody
    converted.assert_awaited_once()


@pytest.mark.parametrize("answer", [False, None])
async def test_cancel_or_no_answer_changes_nothing(answer):
    converted, texts, _held = await _run(answer=answer)
    converted.assert_not_awaited()
    assert texts[-1] == ":x: Cancelled — nothing changed."


async def test_a_group_with_no_chat_is_converted_without_asking():
    converted, texts, held = await _run(chat=False)
    converted.assert_awaited_once()
    assert held == [] and len(texts) == 1


async def test_a_target_that_changed_while_asking_is_left_alone():
    converted, texts, _held = await _run(owner_after=make_round(id=6, target_puzzle_id=PID))
    converted.assert_not_awaited()
    assert "nothing changed" in texts[-1]


@pytest.mark.parametrize("sheet_failed", [False, True])
async def test_a_chat_that_would_not_delete_is_said_even_when_a_sheet_failed_too(sheet_failed):
    async def convert(*_args, warnings):
        warnings.append("the chat is still there")
        if sheet_failed:
            raise RuntimeError("sheet trouble")
    _converted, texts, _held = await _run(service=convert)
    assert texts[-1] == ":warning: the chat is still there"
    assert ("sheet trouble" in texts[-2]) is sheet_failed
