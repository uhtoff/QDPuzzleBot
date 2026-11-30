"""!delete_group [keep|all] (2026-11-29): keep the puzzles, delete them too,
or (no argument) choose on a three-button prompt before any lock. Every prompt
says exactly what is deleted and kept, with names and counts."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_cog, make_ctx, make_hunt, make_puzzle, make_round


def _fake_choice_view(value):
    made = []

    class _View:
        def __init__(self, author_id, choices, *, timeout=30.0):
            self.author_id = author_id
            self.choices = choices
            self.value = None
            self.message = None
            made.append(self)

        async def wait(self):
            self.value = value

    return _View, made


def _members():
    meta = make_puzzle(id=3, name="C", tags=[7], is_target=True)
    a = make_puzzle(id=4, name="A", tags=[7])
    b = make_puzzle(id=5, name="B", tags=[7, 8])      # shared with another round
    d = make_puzzle(id=6, name="D", tags=[7])
    return [meta, a, b, d]


def _setup(members=None, target=3, type_="Metapuzzle"):
    tag_group = make_round(id=7, name="Alpha", target_puzzle_id=target)
    tag_group.type = type_
    cog = make_cog(hunt=make_hunt(channel_id=999))
    cog.bot = MagicMock()
    general = MagicMock(send=AsyncMock())
    cog.bot.get_channel.return_value = general
    cog.get_channel_type = lambda ctx: type_
    cog.get_tag_group = lambda ctx: tag_group
    cog._confirm_destructive = AsyncMock(return_value=True)
    cog.service.delete_round = AsyncMock(return_value=[])
    ctx = make_ctx()
    cog.environment = {ctx.message.id: {"puzzle": None, "tag_group": tag_group}}
    return cog, ctx, tag_group, _members() if members is None else members


def _other_meta_group(kw):
    assert set(kw) == {"target_puzzle_id"}, kw
    g = make_round(id=8, name="Other", target_puzzle_id=kw["target_puzzle_id"])
    g.type = "Metapuzzle"
    return g


async def _run(cog, ctx, members, *args, view_cls=None):
    from bot.cogs.puzzles import Puzzles
    # bot.store.*: run_group_locked re-reads the group (and its members) under
    # the lock (G3); the group is unchanged here.
    rdb = MagicMock()
    rdb.get_by_attr.return_value = cog.get_tag_group(ctx)
    # The prompt names a kept member that is another group's target by that
    # group's kind; every such group here is a Metapuzzle (a "meta").
    other = MagicMock()
    other.get_by_attr.side_effect = lambda **kw: _other_meta_group(kw)
    with patch("bot.cogs.puzzles.PuzzleJsonDb") as PuzzleDb, \
         patch("bot.store.PuzzleJsonDb", PuzzleDb), patch("bot.store.TagGroupJsonDb", rdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", other), \
         patch("bot.cogs.puzzles.ChoiceView", view_cls or MagicMock()):
        PuzzleDb.get_all_from_tag_group.return_value = members
        await Puzzles.delete_round.callback(cog, ctx, *args)


@pytest.mark.asyncio
async def test_keep_passes_keep_puzzles_true_after_an_accurate_confirm():
    cog, ctx, group, members = _setup()
    await _run(cog, ctx, members, "keep")
    cog.service.delete_round.assert_awaited_once()
    assert cog.service.delete_round.await_args.kwargs["keep_puzzles"] is True
    text = cog._confirm_destructive.await_args.args[1]
    assert text == ("Delete group **Alpha**? Its meta **C** (channel, chat history and sheet) "
                    "and its general chat channel, if it has one, are deleted; the other 3 "
                    "puzzles are kept and moved to another group they're in, or else the "
                    "hunt's general category.")


@pytest.mark.asyncio
async def test_all_passes_keep_puzzles_false_with_confirm():
    cog, ctx, group, members = _setup()
    await _run(cog, ctx, members, "ALL")
    assert cog.service.delete_round.await_args.kwargs["keep_puzzles"] is False
    text = cog._confirm_destructive.await_args.args[1]
    # 3 deleted (the meta, A, D); B is shared and kept.
    assert text.startswith("Delete group **Alpha** and 3 puzzles:")
    assert "**B** is shared with another group, so it's kept." in text


@pytest.mark.asyncio
async def test_all_declined_at_confirm_deletes_nothing():
    cog, ctx, group, members = _setup()
    cog._confirm_destructive = AsyncMock(return_value=False)
    await _run(cog, ctx, members, "all")
    cog.service.delete_round.assert_not_awaited()


@pytest.mark.asyncio
async def test_bad_mode_is_a_usage_error():
    cog, ctx, group, members = _setup()
    await _run(cog, ctx, members, "everything")
    cog.service.delete_round.assert_not_awaited()
    cog._confirm_destructive.assert_not_awaited()
    assert "Usage: `!delete_group [keep|all]`" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", ["cancel", None])
async def test_no_arg_prompts_and_cancel_does_nothing(choice):
    cog, ctx, group, members = _setup()
    view_cls, made = _fake_choice_view(choice)
    with patch("bot.cogs.puzzles.puzzles_lock") as lock_mock:
        await _run(cog, ctx, members, view_cls=view_cls)
    [view] = made
    assert [(k, label) for k, label, _ in view.choices] == [
        ("keep", "Group and its meta — keep the other 3 puzzles"),
        ("all", "Group, its meta and 2 other puzzles"), ("cancel", "Cancel")]
    import discord
    assert view.choices[1][2] is discord.ButtonStyle.danger
    lock_mock.assert_not_called()
    cog.service.delete_round.assert_not_awaited()
    cog._confirm_destructive.assert_not_awaited()
    assert ":x: Cancelled — nothing was deleted." in [c.args[0] for c in ctx.send.await_args_list]


@pytest.mark.asyncio
async def test_no_arg_keep_proceeds_without_a_second_confirm():
    cog, ctx, group, members = _setup()
    view_cls, made = _fake_choice_view("keep")
    await _run(cog, ctx, members, view_cls=view_cls)
    prompt = ctx.send.await_args_list[0].args[0]
    assert ("**Group and its meta — keep the other 3 puzzles:** Delete group **Alpha**? "
            "Its meta **C**") in prompt
    assert "**Group, its meta and 2 other puzzles:** Delete group **Alpha** and 3 puzzles" in prompt
    cog._confirm_destructive.assert_not_awaited()
    assert cog.service.delete_round.await_args.kwargs["keep_puzzles"] is True


@pytest.mark.asyncio
async def test_no_arg_all_still_goes_through_the_destructive_confirm():
    cog, ctx, group, members = _setup()
    view_cls, made = _fake_choice_view("all")
    cog._confirm_destructive = AsyncMock(return_value=False)
    await _run(cog, ctx, members, view_cls=view_cls)
    cog._confirm_destructive.assert_awaited_once()
    cog.service.delete_round.assert_not_awaited()


def test_bare_group_keep_text_says_only_its_chat_goes():
    from bot.cogs.puzzles import Puzzles
    group = make_round(id=7, name="Loose", target_puzzle_id=0)
    members = [make_puzzle(id=4, tags=[7]), make_puzzle(id=5, tags=[7])]
    assert Puzzles._delete_round_text(group, members, keep=True) == (
        "Delete group **Loose**? Its general chat channel is deleted; its 2 puzzles are kept "
        "and moved to another group they're in, or else the hunt's general category.")


@pytest.mark.asyncio
@pytest.mark.parametrize("members, target", [
    ([], 0),                                                    # empty bare group
    ([make_puzzle(id=3, name="C", tags=[7], is_target=True)], 3),   # only its meta
], ids=["empty-group", "only-the-meta"])
async def test_no_arg_with_nothing_to_keep_skips_the_choice(members, target):
    """Keeping and deleting the puzzles are the same when the group holds no
    puzzle but its own target: no three-button prompt, straight to the
    destructive confirm, then a full delete."""
    cog, ctx, group, _ = _setup(members=members, target=target,
                                type_="Group" if not target else "Metapuzzle")
    view_cls, made = _fake_choice_view("keep")
    await _run(cog, ctx, members, view_cls=view_cls)
    assert made == []
    cog._confirm_destructive.assert_awaited_once()
    assert cog.service.delete_round.await_args.kwargs["keep_puzzles"] is False


@pytest.mark.asyncio
async def test_no_arg_with_one_other_puzzle_still_asks():
    members = _members()[:2]          # the meta + A
    cog, ctx, group, _ = _setup(members=members)
    view_cls, made = _fake_choice_view("cancel")
    await _run(cog, ctx, members, view_cls=view_cls)
    assert len(made) == 1


# Russ, 2026-11-30: a metameta whose only other member is a sub-meta (another
# group's target) offered to delete "all" of it, though a full delete keeps the
# sub-meta and so removes nothing more than keeping. The buttons count only what
# is really deleted, and the full-delete button goes when it would add nothing.

def _metameta_members():
    mm = make_puzzle(id=3, name="Meta Meta", tags=[7], is_target=True)
    sub = make_puzzle(id=9, name="Sub Meta", tags=[7], is_target=True)   # group 8's meta
    return [mm, sub]


@pytest.mark.asyncio
async def test_metameta_offers_only_keep_and_names_the_sub_meta():
    members = _metameta_members()
    cog, ctx, group, _ = _setup(members=members)
    view_cls, made = _fake_choice_view("keep")
    await _run(cog, ctx, members, view_cls=view_cls)
    [view] = made
    assert [(k, label) for k, label, _ in view.choices] == [
        ("keep", "Group and its meta — keep the other 1 puzzle"), ("cancel", "Cancel")]
    prompt = ctx.send.await_args_list[0].args[0]
    assert "**Sub Meta** is another group's meta, so it's kept." in prompt
    assert cog.service.delete_round.await_args.kwargs["keep_puzzles"] is True


@pytest.mark.asyncio
async def test_shared_feeder_alone_offers_only_keep_and_names_it():
    members = [make_puzzle(id=3, name="C", tags=[7], is_target=True),
               make_puzzle(id=5, name="B", tags=[7, 8])]
    cog, ctx, group, _ = _setup(members=members)
    view_cls, made = _fake_choice_view("cancel")
    await _run(cog, ctx, members, view_cls=view_cls)
    [view] = made
    assert [(k, label) for k, label, _ in view.choices] == [
        ("keep", "Group and its meta — keep the other 1 puzzle"), ("cancel", "Cancel")]
    prompt = ctx.send.await_args_list[0].args[0]
    assert "**B** is shared with another group, so it's kept." in prompt
    cog.service.delete_round.assert_not_awaited()


@pytest.mark.asyncio
async def test_deletable_members_offer_both_counting_only_the_exclusive_ones():
    cog, ctx, group, members = _setup()
    view_cls, made = _fake_choice_view("cancel")
    await _run(cog, ctx, members, view_cls=view_cls)
    [view] = made
    assert [(k, label) for k, label, _ in view.choices] == [
        ("keep", "Group and its meta — keep the other 3 puzzles"),
        ("all", "Group, its meta and 2 other puzzles"), ("cancel", "Cancel")]
    prompt = ctx.send.await_args_list[0].args[0]
    assert "**B** is shared with another group, so it's kept." in prompt


def test_full_delete_rule_is_the_services():
    """One rule: the prompt and delete_round both use full_delete_puzzles."""
    from bot.core.puzzle_service import full_delete_puzzles
    group = make_round(id=7, name="Alpha", target_puzzle_id=3)
    members = _members() + _metameta_members()[1:]
    assert [p.id for p in full_delete_puzzles(group, members)] == [3, 4, 6]
