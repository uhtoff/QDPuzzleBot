"""!convert_to_group asks what happens to the meta: Keep (as an ordinary puzzle),
Delete, or Cancel. Nothing is guessed: no answer changes nothing, and Delete asks
a second time, as !make_target's does.

No lock is held while a question waits (the convert takes its own in
_convert_to_type_locked), so the puzzle is checked again under the lock: still
this group's target, or nothing is changed.

Helpers are local to this file (the parallel runner shards by file).
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from bot.core.errors import OldTargetNotDeleted, SheetRefreshError
from bot.core.locks import _PUZZLE_LOCKS
from bot.core.puzzle_service import OldTargetDeletion
from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round

PID, GID, CHAT_ID, PLUM_CHANNEL = 9501, 9502, 321, 555


class _World:
    """!convert_to_group typed in Plum's channel, Plum being the target of Orchard."""

    def __init__(self, *, choice, confirm=None, can_delete=True, chat_used=False,
                 in_channel=PLUM_CHANNEL, in_thread_of=None, chat=True):
        from bot.cogs.puzzles import Puzzles

        self.meta = make_puzzle(id=PID, name="Plum", is_target=True, channel_id=PLUM_CHANNEL)
        self.group = make_round(id=GID, name="Orchard", target_puzzle_id=PID)
        self.group.type, self.group.chat_channel_id = "Metapuzzle", CHAT_ID if chat else 0
        self.plain = make_round(id=GID, name="Orchard", target_puzzle_id=0)
        self.plain.type, self.plain.chat_channel_id = "Group", self.group.chat_channel_id
        self.owner = self.group       # whose target Plum is, as read each time
        self.choice, self.confirm = choice, confirm
        self.offered, self.held = [], []

        bot = MagicMock()
        bot.get_cog.return_value = None
        self.general = MagicMock(send=AsyncMock())
        bot.get_channel.return_value = self.general
        self.cog = cog = Puzzles(bot)
        cog.get_puzzle = lambda ctx: self.meta
        cog.get_hunt = lambda ctx: make_hunt()
        cog.info = AsyncMock()
        cog.service = MagicMock()
        cog.service.can_delete_target = MagicMock(return_value=can_delete)
        cog.service.target_chat_used = AsyncMock(return_value=chat_used)
        cog.service.convert_to_type = AsyncMock(return_value=(self.plain, "2 changed"))

        self.ctx = ctx = make_ctx(channel_id=in_channel)
        ctx.interaction = None
        ctx.channel.parent_id = in_thread_of
        ctx.channel.send = ctx.send
        self.chat = MagicMock(id=CHAT_ID, send=AsyncMock())
        ctx.guild.get_channel.side_effect = lambda cid: self.chat if cid == CHAT_ID else None

    def _view(self, answer):
        world = self

        class _View:
            def __init__(self, author_id, choices=None, *, timeout=30.0, confirm_label=None):
                assert author_id == world.ctx.author.id
                self.value = self.message = None
                world.offered.append([key for key, _label, _style in choices]
                                     if choices else confirm_label)

            async def wait(self):
                world.held.append(_PUZZLE_LOCKS[PID].locked())
                self.value = answer() if callable(answer) else answer
        return _View

    async def run(self):
        from bot.cogs.puzzles import Puzzles

        pdb = MagicMock()
        pdb.get_by_attr.side_effect = lambda **kw: self.meta
        pdb.get_all_from_tag_group.return_value = []
        rdb = MagicMock()
        rdb.get_by_attr.side_effect = lambda **kw: (
            self.owner if "target_puzzle_id" in kw else self.plain)
        with patch("bot.cogs.puzzles.PuzzleJsonDb", pdb), patch("bot.store.PuzzleJsonDb", pdb), \
             patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), \
             patch("bot.store.TagGroupJsonDb", rdb), \
             patch("bot.cogs.puzzles.ChoiceView", self._view(self.choice)), \
             patch("bot.cogs.puzzles.ConfirmView", self._view(self.confirm)):
            await asyncio.wait_for(Puzzles.convert_to_group.callback(self.cog, self.ctx), timeout=5)
        return self

    @property
    def on_target(self):
        """The choice the service was called with, or None when it was not called."""
        call = self.cog.service.convert_to_type.await_args
        if call is None:
            return None
        assert call.args[2:] == (self.meta, "Group")
        return call.kwargs["on_target"]


def _texts(send):
    return [c.args[0] for c in send.await_args_list if c.args]


@pytest.mark.asyncio
async def test_it_offers_keep_delete_and_cancel_with_no_lock_held():
    w = await _World(choice="keep").run()
    assert w.offered == [["keep", "delete", "cancel"]]
    assert w.held == [False]
    assert w.on_target == "keep"
    assert _texts(w.ctx.send)[-1] == (
        ":white_check_mark: Orchard is now a plain group; Plum stays in it as an "
        "ordinary puzzle.")
    w.cog.info.assert_not_awaited()       # the channel is still Plum's


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", [None, "cancel"])
async def test_no_answer_or_cancel_changes_nothing(choice):
    w = await _World(choice=choice).run()
    assert w.on_target is None
    assert _texts(w.ctx.send)[-1] == ":x: Cancelled — nothing changed."


@pytest.mark.asyncio
@pytest.mark.parametrize("confirm", [None, False])
async def test_delete_asks_again_and_no_answer_there_changes_nothing(confirm):
    w = await _World(choice="delete", confirm=confirm).run()
    assert w.offered == [["keep", "delete", "cancel"], "Delete Plum"]
    assert w.held == [False, False]
    assert w.on_target is None
    assert _texts(w.ctx.send)[-1] == ":x: Cancelled — nothing changed."


@pytest.mark.asyncio
@pytest.mark.parametrize("used", [True, False])
async def test_the_second_question_says_what_goes_and_whether_people_posted(used):
    w = await _World(choice="delete", confirm=True, chat_used=used).run()
    asked = _texts(w.ctx.send)[1]
    for part in ("Plum", "its channel (and chat history)", "its sheet", "its record",
                 "can't be undone"):
        assert part in asked
    assert ("People have posted in its chat." in asked) is used
    # The command itself is a message there, and is not a post that counts.
    w.cog.service.target_chat_used.assert_awaited_once_with(
        w.ctx.guild, w.meta, ignore_message_id=w.ctx.message.id)
    assert w.on_target == "delete"


@pytest.mark.asyncio
async def test_a_group_with_no_category_is_not_offered_delete():
    w = await _World(choice="keep", can_delete=False).run()
    assert w.offered == [["keep", "cancel"]]
    assert "only" in _texts(w.ctx.send)[0]         # says why
    assert w.on_target == "keep"


@pytest.mark.asyncio
@pytest.mark.parametrize("where", [
    {"in_channel": PLUM_CHANNEL}, {"in_channel": 8, "in_thread_of": PLUM_CHANNEL}])
async def test_the_reply_goes_to_the_chat_when_the_channel_typed_in_was_deleted(where):
    w = _World(choice="delete", confirm=True, **where)
    w.cog.service.convert_to_type.return_value = (w.plain, "2 changed. Plum was deleted.")
    await w.run()
    assert _texts(w.chat.send) == [
        ":white_check_mark: Orchard is now a plain group. 2 changed. Plum was deleted."]
    assert not any("plain group." in t for t in _texts(w.ctx.send))


@pytest.mark.asyncio
async def test_with_no_chat_that_reply_goes_to_the_hunts_channel():
    w = await _World(choice="delete", confirm=True, chat=False).run()
    assert len(_texts(w.general.send)) == 1


@pytest.mark.asyncio
async def test_a_delete_typed_elsewhere_is_answered_there():
    w = await _World(choice="delete", confirm=True, in_channel=777).run()
    assert "Orchard is now a plain group" in _texts(w.ctx.send)[-1]
    w.chat.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_delete_that_did_not_finish_is_told_where_it_was_typed():
    w = _World(choice="delete", confirm=True)
    note = "Plum's sheet could not be deleted, so Plum was kept."
    w.cog.service.convert_to_type.side_effect = OldTargetNotDeleted(
        OldTargetDeletion(False, note))
    await w.run()
    assert _texts(w.ctx.send)[-2:] == [
        ":white_check_mark: Orchard is now a plain group.", f":warning: {note}"]
    w.chat.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_stale_sheet_after_the_delete_is_told_in_the_chat():
    w = _World(choice="delete", confirm=True)
    exc = SheetRefreshError(failed_group_ids=[20])
    exc.old_target_deletion = OldTargetDeletion(True, "Plum was deleted.")
    exc.channel_deleted = True
    w.cog.service.convert_to_type.side_effect = exc
    await w.run()
    assert _texts(w.chat.send) == [
        ":white_check_mark: Orchard is now a plain group. Plum was deleted.",
        f":warning: {exc}"]


@pytest.mark.asyncio
async def test_a_stale_sheet_after_keep_is_a_saved_change():
    w = _World(choice="keep")
    exc = SheetRefreshError(failed_group_ids=[20])
    w.cog.service.convert_to_type.side_effect = exc
    await w.run()
    assert _texts(w.ctx.send)[-2:] == [
        ":white_check_mark: Orchard is now a plain group; Plum stays in it as an "
        "ordinary puzzle.", f":warning: {exc}"]


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", ["keep", "delete"])
async def test_refused_when_the_target_changed_while_the_question_was_open(choice):
    """Someone made another puzzle Orchard's target meanwhile, and Plum the target
    of a different group: what was asked no longer holds."""
    w = _World(choice=choice, confirm=True)

    def answer():
        w.owner = make_round(id=77, name="Elsewhere", target_puzzle_id=PID)
        return choice
    w.choice = answer
    await w.run()
    assert w.on_target is None
    assert "changed while you were deciding" in _texts(w.ctx.send)[-1]


@pytest.mark.asyncio
async def test_a_category_lost_meanwhile_is_said_in_a_sentence():
    w = _World(choice="delete", confirm=True)
    w.cog.service.convert_to_type.side_effect = RuntimeError("no_category_keep_only")
    await w.run()
    said = _texts(w.ctx.send)[-1]
    assert said.startswith(":x: ") and "no_category_keep_only" not in said
    assert "Nothing was changed" in said


@pytest.mark.asyncio
async def test_a_raw_sheets_error_is_a_saved_change_not_a_failure():
    """As the web route has it: the type change is committed before any sheet is
    written, so on_command_error's "may not have been saved" would be wrong."""
    w = _World(choice="keep")
    w.cog.service.convert_to_type.side_effect = HttpError(MagicMock(status=503), b"down")
    await w.run()
    assert _texts(w.ctx.send)[-2:] == [
        ":white_check_mark: Orchard is now a plain group; Plum stays in it as an "
        "ordinary puzzle.",
        ":warning: A sheet update failed; the change is saved."]
