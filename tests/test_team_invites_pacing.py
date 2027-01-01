"""Invite DMs are paced. Discord blocks a bot that opens DMs too fast, so there is a
gap between them, and on "too fast" the run holds back, tries the SAME person again
and carries on; if Discord keeps refusing it stops, naming who is still to be
invited, and a re-run picks up there."""
import asyncio
from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.team_servers import TeamServers
from bot.core import team_invites
from bot.core.team_invites import InviteReport
from tests.test_team_invites import HUNT_ID, ROSTER, World, _hunt, _person


def _too_fast(status=403, code=40003):
    return discord.HTTPException(MagicMock(status=status, reason="no"),
                                 {"code": code, "message": "You are opening direct messages too fast"})


def _waits():
    return [c.args[0] for c in team_invites._sleep.await_args_list]


def _holds():
    return [w for w in _waits() if w in team_invites.HOLD_BACKS]


async def test_there_is_a_gap_between_people_but_not_before_the_first():
    w = World(members=[_person(1, "Ann"), _person(2, "Bob"), _person(3, "Cat")])
    with patch("bot.core.team_invites._clock", return_value=1000.0):
        await w.send()
    assert _waits() == [team_invites.DM_GAP] * 2


@pytest.mark.parametrize("error", [_too_fast(), _too_fast(429, 0)])
async def test_too_fast_waits_then_invites_the_same_person_and_carries_on(error):
    ann, bob = _person(1, "Ann"), _person(2, "Bob")
    ann.send = AsyncMock(side_effect=[error, error, None])
    w = World(members=[ann, bob])
    report, idb, hdb = await w.send()
    assert report.sent == ["Ann", "Bob"]
    assert report.failed == [] and report.held_up == []
    assert _holds() == list(team_invites.HOLD_BACKS[:2])
    # The invite made for Ann is kept through the wait, not remade.
    assert [c.args[1:] for c in idb.record.call_args_list] == [(1, "code1"), (2, "code2")]
    w.invites[0].delete.assert_not_awaited()
    hdb.mark_invites_sent.assert_called_once_with(HUNT_ID)
    told = [c.args[0] for c in w.cmds.send.await_args_list]
    assert len(told) == 2 and all("too fast" in t and "carry on" in t for t in told)


async def test_a_success_starts_the_waits_from_the_shortest_again():
    ann, bob = _person(1, "Ann"), _person(2, "Bob")
    ann.send = AsyncMock(side_effect=[_too_fast(), None])
    bob.send = AsyncMock(side_effect=[_too_fast(), None])
    await World(members=[ann, bob]).send()
    assert _holds() == [team_invites.HOLD_BACKS[0]] * 2


async def test_still_too_fast_after_every_wait_stops_and_names_who_is_left():
    ann, bob, cat, dee, eve = (_person(1, "Ann"), _person(2, "Bob"), _person(3, "Cat"),
                               _person(4, "Dee"), _person(5, "Eve"))
    bob.send = AsyncMock(side_effect=_too_fast())
    w = World(members=[ann, bob, cat, dee, eve], here=[dee], invited={5})
    report, idb, hdb = await w.send()
    assert report.sent == ["Ann"] and report.failed == []
    assert report.held_up == ["Bob", "Cat"]
    assert _holds() == list(team_invites.HOLD_BACKS)
    cat.send.assert_not_awaited()
    w.invites[1].delete.assert_awaited_once()
    hdb.mark_invites_sent.assert_not_called()
    text = team_invites.report_text(report)
    assert "Bob, Cat" in text and "again" in text and "automatically" not in text


async def test_after_giving_up_the_next_dm_is_refused_without_bothering_discord():
    """A queue of late joiners must not each go through the whole set of waits."""
    ann, bob = _person(1, "Ann"), _person(2, "Bob")
    ann.send = AsyncMock(side_effect=_too_fast())
    with patch("bot.core.team_invites._clock", return_value=1000.0) as clock:
        await World(members=[ann]).send()
        report, _, _ = await World(members=[bob]).send()
        assert report.held_up == ["Bob"]
        bob.send.assert_not_awaited()
        clock.return_value = 1000.0 + team_invites.COOL_OFF
        report, _, _ = await World(members=[bob]).send()
    assert report.sent == ["Bob"]


async def test_someone_who_loses_the_role_during_a_wait_is_not_invited():
    ann, bob = _person(1, "Ann"), _person(2, "Bob")
    ann.send = AsyncMock(side_effect=_too_fast())
    team_invites._sleep.side_effect = lambda s: ann.roles.clear()
    w = World(members=[ann, bob])
    report, idb, _ = await w.send()
    assert report.sent == ["Bob"] and report.failed == [] and report.already_invited == 0
    ann.send.assert_awaited_once()
    w.invites[0].delete.assert_awaited_once()


async def test_two_runs_share_one_queue():
    """Two teams' invites at once come from the same bot: never two DMs in flight."""
    now = most = 0

    async def send(text):
        nonlocal now, most
        now += 1
        most = max(most, now)
        for _ in range(5):
            await asyncio.sleep(0)
        now -= 1

    people = [_person(i, f"P{i}") for i in range(1, 5)]
    for p in people:
        p.send = AsyncMock(side_effect=send)
    w1, w2 = World(members=people[:2]), World(members=people[2:])
    with ExitStack() as stack:
        w1.patched(stack)
        stack.enter_context(patch("bot.core.team_invites.role_panel.find_roster_role",
                                  side_effect=[w1.roster, w2.roster]))
        await asyncio.gather(team_invites.send_invites(w1.bot, w1.guild, _hunt()),
                             team_invites.send_invites(w2.bot, w2.guild, _hunt()))
    assert most == 1
    assert all(p.send.await_count == 1 for p in people)


async def test_a_late_joiner_held_up_is_reported_as_too_fast_not_closed_dms():
    fay = _person(5, "Fay")
    fay.send = AsyncMock(side_effect=_too_fast())
    w = World()
    fay.guild = w.hub
    w.bot.get_guild.return_value = w.guild
    with ExitStack() as stack:
        _, hdb = w.patched(stack)
        hdb.live_invited_hunts_for_roster.return_value = [(_hunt(), 2000)]
        stack.enter_context(patch("bot.core.team_invites.hub_channel.post", new=AsyncMock()))
        await team_invites.on_hub_roles_added(w.bot, fay, [ROSTER])
    last = w.cmds.send.await_args.args[0]
    assert "Fay" in last and "too fast" in last and "!send_invites" in last


async def test_invite_player_says_too_fast_and_does_not_blame_closed_dms():
    fay, me = _person(5, "Fay"), _person(9, "Mod")
    fay.send = AsyncMock(side_effect=_too_fast())
    w = World(hub_roles_of={5: {ROSTER}})
    reply, idb = await w.invite_one(fay, me)
    assert reply.startswith(":x:") and "too fast" in reply
    me.send.assert_not_awaited()
    w.invites[0].delete.assert_awaited_once()
    idb.record.assert_not_called()


async def test_roles_lost_are_dealt_with_before_a_new_invite_can_wait_its_turn():
    order = []
    before, after = MagicMock(), MagicMock()
    before.roles, after.roles = [MagicMock(id=1)], [MagicMock(id=2)]
    with patch("bot.cogs.team_servers.access_log.on_roles_changed", new=AsyncMock()), \
         patch("bot.cogs.team_servers.drive_sharing.schedule_member_roles_changed"), \
         patch("bot.cogs.team_servers.team_invites.on_hub_roles_added",
               new=AsyncMock(side_effect=lambda *a: order.append("added"))), \
         patch("bot.cogs.team_servers.team_invites.on_hub_roles_removed",
               new=AsyncMock(side_effect=lambda *a: order.append("removed"))):
        await TeamServers(MagicMock()).on_member_update(before, after)
    assert order == ["removed", "added"]


# --- the report, split -------------------------------------------------------------

def test_a_long_report_is_split_without_losing_or_cutting_a_name():
    names = [f"Puzzler-Number-{i:03d}-{'x' * 15}" for i in range(200)]
    report = InviteReport(sent=names)
    parts = team_invites.report_messages(report)
    assert len(parts) > 1 and all(0 < len(p) <= 2000 for p in parts)
    assert " ".join(" ".join(parts).split()) == " ".join(team_invites.report_text(report).split())
    for name in names:
        assert sum(name in p for p in parts) == 1


def test_a_short_report_is_one_message():
    report = InviteReport(sent=["Ann"])
    assert team_invites.report_messages(report) == [team_invites.report_text(report)]


# --- from the dashboard ------------------------------------------------------------

async def _scheduled(send):
    w = World()
    with patch("bot.core.team_invites.send_invites", new=send):
        await team_invites.schedule_send(w.bot, w.guild, _hunt())
    return [c.args[0] for c in w.cmds.send.await_args_list]


async def test_a_scheduled_run_posts_its_report_in_bot_commands():
    told = await _scheduled(AsyncMock(return_value=InviteReport(sent=["Ann"])))
    assert told == team_invites.report_messages(InviteReport(sent=["Ann"]))


async def test_a_scheduled_run_that_breaks_says_what_to_do():
    told = await _scheduled(AsyncMock(side_effect=RuntimeError("discord down")))
    assert len(told) == 1 and "!send_invites Big Hunt" in told[0]
