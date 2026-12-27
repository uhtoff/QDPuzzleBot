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
    r.permissions.administrator = False
    return r


def _guild(*roles):
    everyone = _role(1, "@everyone", position=0)
    everyone.is_default.return_value = True
    guild = MagicMock()
    guild.roles = [everyone, *roles]
    guild.default_role = everyone
    guild.get_role = lambda rid: next((r for r in guild.roles if r.id == rid), None)
    return guild


def _hunt(role_id=10, roster_role_id=0, archived=False, leaving=None):
    hunt = MagicMock()
    hunt.id, hunt.role_id = 5, role_id
    hunt.roster_role_id, hunt.archived, hunt.leaving_role_ids = roster_role_id, archived, leaving
    return hunt


def _channel(overwrites, name="general", fails=False):
    c = MagicMock()
    c.name = name
    c.overwrites = overwrites
    c.edit = AsyncMock(side_effect=discord.HTTPException(MagicMock(), "no") if fails else None)
    return c


def _sees(value=True, **more):
    return discord.PermissionOverwrite(view_channel=value, **more)


def _category(name="Cat", fails=False, channels=(), overwrites=None):
    c = MagicMock()
    c.name = name
    c.channels = list(channels)
    c.overwrites = overwrites or {}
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
    assert _service().gating_role_choices(_guild(low, bot_role, high), _hunt()) == [high, low]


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


# --- the channels inside the categories ---------------------------------------
# Discord does not reliably carry a category edit down to its channels (user,
# 2026-12-26: #general stayed visible to the whole server after a role change).

def _written(channel):
    return channel.edit.await_args.kwargs["overwrites"]


@pytest.mark.asyncio
async def test_an_unsynced_open_channel_is_shut_to_everyone_but_the_new_role():
    new = _role(20, "New")
    guild = _guild(_role(10, "Old"), new)
    general = _channel({})
    cat = _category(channels=[general], overwrites={guild.default_role: _sees(False)})
    await _regate(guild, _hunt(10), [cat], role_id=20)
    assert _written(general)[guild.default_role].view_channel is False
    assert _written(general)[new].view_channel is True
    assert _written(general)[guild.me].view_channel is True


@pytest.mark.asyncio
async def test_an_unsynced_channel_swaps_the_old_role_and_keeps_its_other_permissions():
    old, new, helper = _role(10, "Old"), _role(20, "New"), _role(60, "Helper")
    guild = _guild(old, new, helper)
    channel = _channel({old: _sees(), helper: _sees(send_messages=False),
                        guild.default_role: _sees(False, add_reactions=False)})
    await _regate(guild, _hunt(10), [_category(channels=[channel])], role_id=20)
    written = _written(channel)
    assert old not in written
    assert written[helper] == _sees(send_messages=False)
    assert written[guild.default_role] == _sees(False, add_reactions=False)
    assert written[new].view_channel is True


@pytest.mark.asyncio
async def test_a_synced_channel_stays_synced_with_its_category():
    old, new, hand_added = _role(10, "Old"), _role(20, "New"), _role(60, "Observer")
    guild = _guild(old, new, hand_added)
    before = {old: _sees(), hand_added: _sees()}
    channel = _channel(dict(before))
    cat = _category(channels=[channel], overwrites=dict(before))
    await _regate(guild, _hunt(10), [cat], role_id=20)
    assert _written(channel) == cat.edit.await_args.kwargs["overwrites"]


@pytest.mark.asyncio
async def test_a_channel_that_cannot_be_edited_is_reported_and_the_rest_still_are():
    guild = _guild(_role(20, "New"))
    bad, good = _channel({}, "bad", fails=True), _channel({}, "good")
    failed, _, _ = await _regate(guild, _hunt(10), [_category(channels=[bad, good])], role_id=20)
    assert failed == ["bad"]
    good.edit.assert_awaited_once()


@pytest.mark.asyncio
async def test_picking_the_current_role_again_repairs_the_channels():
    current = _role(10, "Current")
    guild = _guild(current)
    general = _channel({})
    await _regate(guild, _hunt(10), [_category(channels=[general])], role_id=10)
    assert _written(general)[current].view_channel is True
    assert _written(general)[guild.default_role].view_channel is False


# --- retrying a change that Discord refused partway ---------------------------

async def _failed_then(first_role, then_role, *roles, held):
    """Move the hunt from role 10 to *first_role* with one channel refusing, then
    to *then_role* with Discord working. Returns (hunt, channel, both hdb mocks)."""
    guild, hunt = _guild(*roles), _hunt(10)
    channel = _channel(held, fails=True)
    cat = _category(channels=[channel], overwrites={roles[0]: _sees()})
    failed, hdb1, _ = await _regate(guild, hunt, [cat], role_id=first_role)
    assert failed == ["general"]
    cat.overwrites = cat.edit.await_args.kwargs["overwrites"]
    channel.edit = AsyncMock()
    failed, hdb2, _ = await _regate(guild, hunt, [cat], role_id=then_role)
    assert failed == []
    return hunt, channel, hdb1, hdb2


@pytest.mark.asyncio
async def test_a_retry_shuts_out_the_old_role_and_keeps_other_permissions():
    wrong, right, helper = _role(10, "Wrong"), _role(20, "Right"), _role(60, "Helper")
    hunt, channel, hdb1, hdb2 = await _failed_then(
        20, 20, wrong, right, helper, held={wrong: _sees(), helper: _sees(send_messages=False)})
    written = _written(channel)
    assert wrong not in written
    assert written[right].view_channel is True
    assert written[helper] == _sees(send_messages=False)
    hdb1.set_leaving_role_ids.assert_called_once_with(5, "10")
    hdb1.clear_leaving_role_ids.assert_not_called()
    hdb2.clear_leaving_role_ids.assert_called_once_with(5, 20, "10")
    assert hunt.leaving_role_ids is None


@pytest.mark.asyncio
async def test_a_third_role_after_a_failure_shuts_out_both_earlier_ones():
    wrong, right, third = _role(10, "Wrong"), _role(20, "Right"), _role(30, "Third")
    _, channel, _, hdb2 = await _failed_then(
        20, 30, wrong, right, third, held={wrong: _sees(), right: _sees()})
    written = _written(channel)
    assert wrong not in written and right not in written
    assert written[third].view_channel is True
    hdb2.set_leaving_role_ids.assert_called_once_with(5, "10,20")


@pytest.mark.asyncio
async def test_going_back_to_the_first_role_after_a_failure_does_not_shut_it_out():
    wrong, right = _role(10, "Wrong"), _role(20, "Right")
    _, channel, _, _ = await _failed_then(20, 10, wrong, right, held={wrong: _sees()})
    assert _written(channel)[wrong].view_channel is True
    assert right not in _written(channel)


# --- what is refused ----------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("roster,refused", [(700, True), (0, False)])
async def test_an_admin_role_is_refused_only_where_the_lobby_hands_the_role_out(roster, refused):
    mod, server_admin, team = _role(40, "mod"), _role(50, "Boss"), _role(20, "Team")
    server_admin.permissions.administrator = True
    guild, hunt, cat = _guild(mod, server_admin, team), _hunt(10, roster_role_id=roster), _category()
    with patch("bot.core.role_gate.tier_role_ids", return_value=frozenset({40})):
        offered = _service().gating_role_choices(guild, hunt)
        assert team in offered and (mod not in offered) is refused
        assert (server_admin not in offered) is refused
        for role in (mod, server_admin):
            if refused:
                with pytest.raises(RuntimeError, match="role_is_admin"):
                    await _regate(guild, hunt, [cat], role_id=role.id)
                assert hunt.role_id == 10
                cat.edit.assert_not_awaited()
            else:
                await _regate(guild, hunt, [cat], role_id=role.id)
                assert hunt.role_id == role.id


@pytest.mark.asyncio
async def test_gating_an_open_team_hunt_to_an_admin_role_is_refused_and_adds_nobody():
    mod, actor = _role(40, "mod"), _member()
    actor.add_roles = AsyncMock()
    hunt = _hunt(0, roster_role_id=700)
    with patch("bot.core.role_gate.tier_role_ids", return_value=frozenset({40})), \
         patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         pytest.raises(RuntimeError, match="role_is_admin"):
        await _service().set_hunt_role(_guild(mod), hunt, role_name="mod", requester=actor,
                                       confirm_existing_role=True)
    actor.add_roles.assert_not_awaited()
    hdb.commit.assert_not_called()


@pytest.mark.asyncio
async def test_an_archived_hunts_role_is_not_changed():
    hunt, cat = _hunt(10, archived=True), _category()
    with pytest.raises(RuntimeError, match="hunt_archived"):
        await _regate(_guild(_role(20, "New")), hunt, [cat], role_id=20)
    assert hunt.role_id == 10
    cat.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_bang_refuses_an_archived_hunt():
    cog, ctx = await _bang(_guild(_role(20, "New")), _hunt(10, archived=True), "New")
    cog.service.regate_hunt.assert_not_awaited()
    cog.service.set_hunt_role.assert_not_awaited()
    assert "Unarchive" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_bang_says_an_admin_role_was_refused():
    from bot.cogs.puzzles import Puzzles

    cog, ctx = MagicMock(), MagicMock()
    ctx.send = AsyncMock()
    ctx.guild = _guild(_role(20, "New"))
    cog.service.regate_hunt = AsyncMock(side_effect=RuntimeError("role_is_admin"))
    await Puzzles._change_hunt_role(cog, ctx, _hunt(10), "New")
    assert "admin role" in ctx.send.await_args.args[0]
