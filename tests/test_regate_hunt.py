"""Changing the team role of a hunt (spec 2026-12-26-root-helping-page-design)."""
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.core.puzzle_service import PuzzleService


def _service():
    bot = MagicMock()
    bot.get_cog.return_value = None
    notifier = MagicMock()
    notifier.board_changed = AsyncMock()
    return PuzzleService(bot, notifier=notifier)


def _member(bot=False):
    m = MagicMock()
    m.bot = bot
    return m


def _role(rid, name, position=1, members=None, managed=False):
    r = MagicMock()
    r.id, r.name, r.position, r.managed = rid, name, position, managed
    r.members = [_member()] if members is None else members
    r.is_default.return_value = False
    return r


def _guild(*roles):
    everyone = _role(1, "@everyone", position=0)
    everyone.is_default.return_value = True
    guild = MagicMock()
    guild.roles = [everyone, *roles]
    guild.default_role = everyone
    guild.get_role = lambda rid: next((r for r in guild.roles if r.id == rid), None)
    return guild


def _hunt(role_id=10):
    hunt = MagicMock()
    hunt.id, hunt.role_id = 5, role_id
    return hunt


def _category(name="Cat", fails=False):
    c = MagicMock()
    c.name = name
    c.edit = AsyncMock(side_effect=discord.HTTPException(MagicMock(), "no") if fails else None)
    return c


async def _regate(guild, hunt, categories=(), **kwargs):
    svc = _service()
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.drive_sharing") as sharing, \
         patch.object(svc, "_hunt_categories", return_value=list(categories)):
        failed = await svc.regate_hunt(guild, hunt, **kwargs)
    return failed, hdb, sharing


def test_choices_leave_out_everyone_and_managed_roles_highest_first():
    low, high = _role(2, "Low", 1), _role(3, "High", 5)
    bot_role = _role(4, "Integration", 9, managed=True)
    assert _service().gating_role_choices(_guild(low, bot_role, high)) == [high, low]


@pytest.mark.asyncio
async def test_regate_moves_every_hunt_category_to_the_new_role():
    old, new = _role(10, "Old"), _role(20, "New")
    guild, hunt = _guild(old, new), _hunt(10)
    cats = [_category("Main"), _category("Main 2"), _category("Voice")]
    failed, hdb, sharing = await _regate(guild, hunt, cats, role_id=20)

    assert failed == []
    assert hunt.role_id == 20
    hdb.commit.assert_called_once_with(hunt)
    sharing.schedule_sync_hunt_shares.assert_called_once()
    for cat in cats:
        overwrites = cat.edit.await_args.kwargs["overwrites"]
        assert overwrites[new].view_channel is True
        assert overwrites[guild.default_role].view_channel is False
        assert old not in overwrites


@pytest.mark.asyncio
async def test_regate_reports_a_category_it_could_not_edit_and_still_saves():
    hunt = _hunt(10)
    failed, hdb, _ = await _regate(
        _guild(_role(20, "New")), hunt, [_category("Bad", fails=True), _category("Ok")], role_id=20)
    assert failed == ["Bad"]
    assert hunt.role_id == 20
    hdb.commit.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("role_id,error", [
    (999, "role_not_found"),
    (1, "role_not_allowed"),      # @everyone
    (30, "role_not_allowed"),     # managed
    (10, "same_role"),
    (40, "role_empty"),
    (50, "role_empty"),           # only bots
])
async def test_regate_refusals_change_nothing(role_id, error):
    guild = _guild(_role(10, "Old"), _role(30, "Managed", managed=True),
                   _role(40, "Empty", members=[]), _role(50, "Bots", members=[_member(bot=True)]))
    hunt, cat = _hunt(10), _category()
    with pytest.raises(RuntimeError, match=error):
        await _regate(guild, hunt, [cat], role_id=role_id)
    assert hunt.role_id == 10
    cat.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_person_changing_it_is_added_so_an_empty_role_is_fine():
    new = _role(40, "Empty", members=[])
    actor = _member()
    actor.add_roles = AsyncMock()
    hunt = _hunt(10)
    await _regate(_guild(new), hunt, role_id=40, actor=actor)
    actor.add_roles.assert_awaited_once()
    assert actor.add_roles.await_args.args == (new,)
    assert hunt.role_id == 40


@pytest.mark.asyncio
async def test_an_actor_who_cannot_be_added_to_an_empty_role_refuses():
    actor = _member()
    actor.add_roles = AsyncMock(side_effect=discord.HTTPException(MagicMock(), "no"))
    hunt = _hunt(10)
    with pytest.raises(RuntimeError, match="role_empty"):
        await _regate(_guild(_role(40, "Empty", members=[])), hunt, role_id=40, actor=actor)
    assert hunt.role_id == 10


# --- !set_hunt_role on a hunt that is already gated ---------------------------

async def _bang(guild, hunt, role_name):
    from bot.cogs.puzzles import Puzzles

    cog = MagicMock()
    cog._change_hunt_role = Puzzles._change_hunt_role.__get__(cog)
    cog.check_is_bot_channel = AsyncMock(return_value=True)
    cog.service.regate_hunt = AsyncMock(return_value=[])
    cog.service.set_hunt_role = AsyncMock(return_value=[])
    ctx = MagicMock()
    ctx.guild = guild
    ctx.send = AsyncMock()
    with patch("bot.cogs.puzzles.HuntJsonDb") as hdb:
        hdb.get_by_name_for_guild.return_value = hunt
        await Puzzles.set_hunt_role.callback(cog, ctx, arg=f"H, {role_name}")
    return cog, ctx


@pytest.mark.asyncio
async def test_bang_changes_a_gated_hunts_role_to_an_existing_role():
    guild, hunt = _guild(_role(10, "Old"), _role(20, "New")), _hunt(10)
    cog, ctx = await _bang(guild, hunt, "New")
    cog.service.regate_hunt.assert_awaited_once_with(guild, hunt, role_id=20, actor=ctx.author)
    cog.service.set_hunt_role.assert_not_awaited()


@pytest.mark.asyncio
async def test_bang_never_creates_a_role_for_a_gated_hunt():
    guild, hunt = _guild(_role(10, "Old")), _hunt(10)
    cog, ctx = await _bang(guild, hunt, "Typo")
    cog.service.regate_hunt.assert_not_awaited()
    cog.service.set_hunt_role.assert_not_awaited()
    assert "Typo" in ctx.send.await_args.args[0]
