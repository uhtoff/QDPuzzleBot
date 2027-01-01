"""Slice 4: private, single-use invites to a team server, and the team role on
arrival (spec docs/superpowers/specs/2026-07-31-fresh-server-per-hunt-team-design.md;
plan docs/superpowers/plans/2026-10-30-team-invites.md).

Who may have the team role is decided by the hub role alone, exactly as the
#lobby Join button decides it (role_panel): an invite is only a way in, and a
forwarded one gets its holder nothing beyond #lobby. hunt_invites records who was
DM'd, so nobody is DM'd twice and a mod can see who hasn't arrived. Invite links
appear only in DMs, never in a channel. Losing the hub role (and hub admin with
it) removes someone from the team server; losing only hub admin costs `mod`.
"""
import asyncio
import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field

import discord

from bot.core import (access_notes, hub_channel, hunt_archive, role_gate, role_panel,
                      server_setup)
from bot.core.constants import ADMIN_ROLES
from bot.store import HuntInviteDb, HuntJsonDb

logger = logging.getLogger(__name__)


class InviteUnavailable(Exception):
    """No invite can be made on the team server; the message names the fix."""


@dataclass
class InviteReport:
    sent: list = field(default_factory=list)     # display names DM'd an invite
    failed: list = field(default_factory=list)   # display names whose DM Discord refused
    held_up: list = field(default_factory=list)  # names not reached: Discord said "too fast"
    already_here: int = 0
    already_invited: int = 0
    error: str = ""                              # set when the run stopped early


def dm_text(hunt, team, url):
    return (f"You're on **{team}** for **{hunt.name}**. Here's your private invite to the "
            f"team server — it works once, so don't pass it on. The hunt channels appear "
            f"as soon as you arrive: {url}")


async def make_invite(guild, hunt):
    """A fresh single-use, never-expiring invite to the team server's #lobby."""
    lobby = discord.utils.get(guild.text_channels, name=server_setup.LOBBY_CHANNEL)
    if lobby is None:
        raise InviteUnavailable(f"this server has no #{server_setup.LOBBY_CHANNEL} channel")
    try:
        return await lobby.create_invite(max_uses=1, max_age=0, unique=True,
                                         reason=f"team invite: {hunt.name}")
    except discord.HTTPException as exc:
        raise InviteUnavailable(f"I couldn't create an invite in #{lobby.name} ({exc})") from exc


async def _discard(invite):
    try:
        await invite.delete(reason="team invite: the DM failed")
    except discord.HTTPException:
        logger.warning("could not delete undelivered invite %s", invite.code)


# -- Pacing ------------------------------------------------------------------------
# Discord refuses, and may go on to block, a bot that opens DMs too fast. It
# publishes no number, so these are judgement, not a documented limit.
DM_GAP = 2                       # seconds between one automatic invite DM and the next
HOLD_BACKS = (60, 300, 900)      # waits after "too fast", before trying the same person again
COOL_OFF = 600                   # after the last wait fails: refuse further DMs for this long
_TOO_FAST_CODE = 40003           # "You are opening direct messages too fast"

_sleep = asyncio.sleep
_clock = time.monotonic


class DmsThrottled(Exception):
    """Discord still says the bot is opening DMs too fast, after every wait."""


class DmQueue:
    """One queue for every automatic invite DM, whichever hunt it is for: the limit
    is on the bot, not on a team. Held through a hold-back, so nothing else DMs."""

    def __init__(self):
        self.lock = asyncio.Lock()
        self.next_at = float("-inf")
        self.closed_until = float("-inf")


_dm_queue = DmQueue()


def _too_fast(exc):
    return exc.status == 429 or exc.code == _TOO_FAST_CODE


def _still_to_invite(guild, hunt, user):
    """Waiting can take minutes: *user* may have arrived or lost the hub role since."""
    return (guild.get_member(user.id) is None
            and hunt.roster_role_id in {r.id for r in user.roles})


def _wait_text(seconds):
    return "1 minute" if seconds == 60 else f"{seconds // 60} minutes"


async def deliver(guild, hunt, team, user):
    """DM *user* a fresh invite and record it, in turn. False if Discord refused the
    DM (nearly always closed DMs): the invite is deleted and nothing recorded, so a
    later run retries them. None if they no longer need one. When Discord says "too
    fast", waits and tries *user* again. Raises DmsThrottled when it still says so
    after the last wait, and InviteUnavailable when no invite can be made at all."""
    async with _dm_queue.lock:
        now = _clock()
        if now < _dm_queue.closed_until:
            raise DmsThrottled
        if now < _dm_queue.next_at:
            await _sleep(_dm_queue.next_at - now)
        if not _still_to_invite(guild, hunt, user):
            return None
        invite = await make_invite(guild, hunt)
        for hold in (*HOLD_BACKS, None):
            try:
                await user.send(dm_text(hunt, team, invite.url))
                break
            except discord.HTTPException as exc:
                # Status + Discord's error code tell closed DMs (403/50007) from
                # anything else. Never the link.
                logger.warning("invite DM to user %s for hunt %s failed: HTTP %s, code %s: %s",
                               user.id, hunt.id, exc.status, exc.code, exc.text)
                if not _too_fast(exc):
                    await _discard(invite)
                    return False
            finally:
                _dm_queue.next_at = _clock() + DM_GAP
            if hold is None:
                _dm_queue.closed_until = _clock() + COOL_OFF
                await _discard(invite)
                raise DmsThrottled
            await _tell_mods(guild, (
                f":hourglass: Discord says I'm sending DMs too fast. I'll wait "
                f"{_wait_text(hold)}, then carry on with the invites for **{hunt.name}**."))
            await _sleep(hold)
            if not _still_to_invite(guild, hunt, user):
                await _discard(invite)
                return None
        HuntInviteDb.record(hunt.id, user.id, invite.code)
        return True


# One lock per (hunt, person): the !send_invites sweep and the late-joiner listener
# can reach the same person at once, and each checks the ledger before awaiting
# Discord. Bounded by roster size, so never pruned.
_delivery_locks = defaultdict(asyncio.Lock)


async def deliver_once(guild, hunt, team, user):
    """deliver(), unless *user* was already invited -- checked under a lock shared
    by every automatic path, so two of them can't both DM. None when skipped.
    !invite_player bypasses this on purpose: it is an explicit reissue."""
    async with _delivery_locks[(hunt.id, user.id)]:
        if user.id in HuntInviteDb.invited_user_ids(hunt.id):
            return None
        return await deliver(guild, hunt, team, user)


async def send_invites(bot, guild, hunt):
    """!send_invites: DM an invite to every holder of the hunt's hub role who is
    neither on this server nor already DM'd, one at a time (see Pacing). A
    completed run (DM failures and all, but not one Discord cut short) stamps hunts.invites_sent_time, which switches on late-joiner DMs."""
    report = InviteReport()
    roster = role_panel.find_roster_role(bot, hunt.roster_role_id) if hunt.roster_role_id else None
    if roster is None:
        report.error = "I can't find this hunt's hub role"
        return report
    if not roster.guild.chunked:
        await roster.guild.chunk()
    attempted = set()  # ids DM'd (or tried) in pass 1; a closed-DM person isn't recorded
    try:
        await _invite_pass(guild, hunt, roster, report, attempted)
    except InviteUnavailable as exc:
        report.error = str(exc)
        return report
    if report.held_up:
        return report
    HuntJsonDb.mark_invites_sent(hunt.id)
    # Anyone given the hub role while the first pass ran was missed by both it and
    # the late-joiner listener (off until the stamp above): one more pass.
    try:
        await _invite_pass(guild, hunt, roster, report, attempted, second=True)
    except InviteUnavailable as exc:
        report.error = str(exc)
    return report


async def _invite_pass(guild, hunt, roster, report, attempted, second=False):
    """One sweep of the hub role's holders, DMing those neither here nor already
    invited. Raises InviteUnavailable when no invite can be made. When Discord will
    take no more DMs, stops and puts everyone not reached in report.held_up."""
    invited = HuntInviteDb.invited_user_ids(hunt.id)
    for person in roster.members:
        if person.bot or person.id in attempted:
            continue
        if guild.get_member(person.id) is not None:
            if not second:
                report.already_here += 1
        elif person.id in invited:
            if not second:
                report.already_invited += 1
        else:
            attempted.add(person.id)
            if report.held_up:
                report.held_up.append(person.display_name)
                continue
            try:
                delivered = await deliver_once(guild, hunt, roster.name, person)
            except DmsThrottled:
                report.held_up.append(person.display_name)
                continue
            if delivered is None:
                # Arrived, lost the role, or DM'd by the late-joiner listener meanwhile.
                if guild.get_member(person.id) is not None:
                    report.already_here += 1
                elif not second and person.id in HuntInviteDb.invited_user_ids(hunt.id):
                    report.already_invited += 1
                continue
            (report.sent if delivered else report.failed).append(person.display_name)


def report_text(report):
    """The !send_invites reply: names, never links."""
    lines = []
    if report.sent:
        lines.append(f":incoming_envelope: Invited {len(report.sent)}: {', '.join(report.sent)}.")
    if report.failed:
        lines.append(f":warning: Couldn't DM {len(report.failed)} (most likely their DMs are closed): "
                     f"{', '.join(report.failed)} — run `!invite_player <user>` for each.")
    skipped = []
    if report.already_here:
        skipped.append(f"{report.already_here} already here")
    if report.already_invited:
        skipped.append(f"{report.already_invited} already invited")
    if skipped:
        lines.append("Skipped: " + ", ".join(skipped) + ".")
    if report.error:
        lines.append(f":x: Stopped: {report.error}. Fix that and re-run; anyone already "
                     "invited is skipped.")
        return "\n".join(lines)
    if report.held_up:
        lines.append(f":hourglass: Stopped: Discord still says I'm sending DMs too fast. Not "
                     f"invited yet ({len(report.held_up)}): {', '.join(report.held_up)}. Leave "
                     "it an hour or so, then run `!send_invites` again: it skips everyone "
                     "already invited.")
        return "\n".join(lines)
    if not lines:
        lines.append("Nobody has the hub role yet, so there was nobody to invite.")
    lines.append("Anyone given the hub role from now on is DM'd an invite automatically.")
    return "\n".join(lines)


_MESSAGE_LIMIT = 1900   # Discord's is 2000


def report_messages(report):
    """report_text as messages Discord will take, broken between lines or words."""
    text, parts = report_text(report), []
    while len(text) > _MESSAGE_LIMIT:
        cut = max(text.rfind("\n", 0, _MESSAGE_LIMIT), text.rfind(", ", 0, _MESSAGE_LIMIT) + 1)
        if cut <= 0:
            cut = _MESSAGE_LIMIT
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [*parts, text]


# Strong references: the loop keeps only a weak one to a bare create_task().
_TASKS: set[asyncio.Task] = set()


def schedule_send(bot, guild, hunt):
    """Run send_invites in the background and post its report in the team server's
    #bot-commands: paced, it outlasts a web request. A bot restart mid-run stops
    it; !send_invites carries on from there."""
    task = asyncio.create_task(_send_and_post(bot, guild, hunt))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return task


async def _send_and_post(bot, guild, hunt):
    try:
        messages = report_messages(await send_invites(bot, guild, hunt))
    except Exception:
        logger.exception("sending invites failed for hunt %s on guild %s", hunt.id, guild.id)
        messages = [f":x: Sending invites failed; the error has been logged. Run "
                    f"`!send_invites {hunt.name}` here to carry on."]
    for message in messages:
        await _tell_mods(guild, message)


async def invite_one(bot, guild, hunt, user, invoker):
    """!invite_player: a fresh invite for one holder of the hub role, DM'd to them,
    or to *invoker* to pass on when their DMs are closed. Returns the reply."""
    roster = role_panel.find_roster_role(bot, hunt.roster_role_id) if hunt.roster_role_id else None
    if roster is None:
        return ":x: I can't find this hunt's hub role."
    on_hub = await hunt_archive.hub_member(roster.guild, user.id)
    if on_hub is None or roster.id not in {r.id for r in on_hub.roles}:
        return (f":x: {user.display_name} doesn't have **{roster.name}** on "
                f"**{roster.guild.name}**, so I won't invite them.")
    if guild.get_member(user.id) is not None:
        return f"{user.display_name} is already on this server."
    try:
        invite = await make_invite(guild, hunt)
    except InviteUnavailable as exc:
        return f":x: {exc}."
    via_invoker = False
    try:
        await user.send(dm_text(hunt, roster.name, invite.url))
    except discord.HTTPException as exc:
        if _too_fast(exc):
            await _discard(invite)
            return (f":x: Discord says I'm sending DMs too fast, so {user.display_name} has "
                    "no invite yet. Wait a few minutes and re-run.")
        try:
            await invoker.send(f"{user.display_name} doesn't accept DMs from me. Pass this "
                               f"single-use invite to them privately: {invite.url}")
        except discord.HTTPException:
            await _discard(invite)
            return (f":x: I couldn't DM {user.display_name} or you. Allow DMs from server "
                    "members (Privacy Settings, on the hub) and re-run.")
        via_invoker = True
    HuntInviteDb.record(hunt.id, user.id, invite.code)
    if via_invoker:
        return (f":incoming_envelope: {user.display_name}'s DMs are closed, so I've DM'd "
                "the invite to you to pass on.")
    return f":incoming_envelope: DM'd a fresh invite to **{user.display_name}**."


# -- Events (routed by bot/cogs/team_servers.py) -----------------------------------

async def on_join(bot, member):
    """Someone joined a server. On a team server, a holder of the hunt's hub role
    gets the team role at once, however they got in; anyone else is left to
    #lobby. Hub admins are not given `mod` here -- they opt in with Join."""
    if member.bot:
        return
    hunt = HuntJsonDb.live_team_hunt_for_guild(member.guild.id)
    if hunt is None:
        return
    roster = role_panel.find_roster_role(bot, hunt.roster_role_id)
    team_role = member.guild.get_role(hunt.role_id)
    if roster is None or team_role is None:
        return
    on_hub = await hunt_archive.hub_member(roster.guild, member.id)
    if on_hub is None or roster.id not in {r.id for r in on_hub.roles}:
        return
    HuntInviteDb.mark_joined(hunt.id, member.id)
    if team_role.id not in {r.id for r in member.roles}:
        access_notes.expect(member.guild.id, member.id, team_role.id, "arrival")
        await member.add_roles(team_role, reason=f"joined with {roster.name} on the hub: {hunt.name}")


async def _tell_mods(guild, text, hub=None):
    """A line for the team server's #bot-commands (owner + mod only); also posted to
    the hub admin channel when *hub* is given."""
    if hub is not None:
        await hub_channel.post(hub, text)
    channel = discord.utils.get(guild.text_channels, name=server_setup.BOT_CHANNEL)
    if channel is None:
        logger.warning("guild %s has no #%s for: %s", guild.id, server_setup.BOT_CHANNEL, text)
        return
    try:
        await channel.send(text)
    except discord.HTTPException:
        logger.exception("could not post to #%s on guild %s", server_setup.BOT_CHANNEL, guild.id)


async def on_hub_roles_added(bot, member, added_role_ids):
    """Someone was given roles. For each that is the hub role of a live hunt whose
    invites have gone out, DM them an invite -- unless they're already on that
    team server or already DM'd. A failed DM is reported by name in the team
    server's #bot-commands, never with the link."""
    if member.bot:
        return
    for role_id in added_role_ids:
        for hunt, guild_snowflake in HuntJsonDb.live_invited_hunts_for_roster(role_id):
            team_guild = bot.get_guild(guild_snowflake)
            if team_guild is None or team_guild.get_member(member.id) is not None:
                continue
            if member.id in HuntInviteDb.invited_user_ids(hunt.id):
                continue
            role = member.guild.get_role(role_id)
            team = role.name if role is not None else "your team"
            try:
                delivered = await deliver_once(team_guild, hunt, team, member)
            except InviteUnavailable as exc:
                logger.warning("late-joiner invite for %s on guild %s: %s",
                               member.id, guild_snowflake, exc)
                await _tell_mods(team_guild, (
                    f":warning: **{member.display_name}** was just given **{team}** on the "
                    f"hub, but I couldn't create an invite: {exc}. Fix that, then run "
                    f"`!invite_player {member.id}` here."), hub=member.guild)
                continue
            except DmsThrottled:
                await _tell_mods(team_guild, (
                    f":hourglass: **{member.display_name}** was just given **{team}** on the "
                    f"hub, but Discord says I'm sending DMs too fast, so they have no invite "
                    f"yet. Leave it an hour or so, then run `!send_invites {hunt.name}` here."),
                    hub=member.guild)
                continue
            if delivered is None:
                continue
            if not delivered:
                await _tell_mods(team_guild, (
                    f":warning: **{member.display_name}** was just given **{team}** on the "
                    f"hub, but I couldn't DM them an invite. Run `!invite_player {member.id}` here."), hub=member.guild)


async def on_hub_roles_removed(bot, member, removed_role_ids):
    """Someone lost roles on a hub. Whoever is no longer entitled to a live hunt's
    team server -- neither its hub role nor hub admin -- is removed from it (or,
    if they never arrived, their unused invite is deleted), and their invite rows
    are forgotten so being given the hub role again DMs a fresh invite. Whoever
    lost hub admin but keeps the hub role loses only `mod`. Mods are told."""
    if member.bot:
        return
    hub = member.guild
    held = {r.id for r in member.roles}
    lost_admin = bool(set(removed_role_ids) & role_gate.tier_role_ids(hub, ADMIN_ROLES))
    is_admin = role_gate.member_holds_tier(held, hub, ADMIN_ROLES)
    for hunt, guild_snowflake in HuntJsonDb.live_team_hunts():
        roster = hub.get_role(hunt.roster_role_id)
        if roster is None:
            continue                                   # another hub's hunt
        if hunt.roster_role_id not in removed_role_ids and not lost_admin:
            continue
        team_guild = bot.get_guild(guild_snowflake)
        if team_guild is None:
            continue
        if roster.id in held or is_admin:
            if lost_admin and not is_admin:
                await _drop_mod(team_guild, member, roster, hunt)
            continue
        await _remove_from_team(team_guild, member, roster, hunt)


async def _drop_mod(team_guild, member, roster, hunt):
    on_team = team_guild.get_member(member.id)
    if on_team is None:
        return
    held = {r.id for r in on_team.roles}
    mods = [r for r in role_panel.admin_roles(team_guild) if r.id in held]
    if not mods:
        return
    for r in mods:
        access_notes.expect(team_guild.id, member.id, r.id, "hub_admin_lost")
    try:
        await on_team.remove_roles(*mods, reason=f"no longer a hub admin: {hunt.name}")
    except discord.HTTPException as exc:
        for r in mods:
            access_notes.discard(team_guild.id, member.id, r.id)
        await _tell_mods(team_guild, (
            f":warning: **{member.display_name}** is no longer a hub admin, but I couldn't "
            f"take {", ".join(f"**{r.name}**" for r in mods)} off them: {exc.text or exc}."),
            hub=member.guild)
        return
    await _tell_mods(team_guild, (
        f":information_source: **{member.display_name}** is no longer a hub admin, so I've "
        f"taken {", ".join(f"**{r.name}**" for r in mods)} off them. They're still on **{roster.name}**."))


async def _remove_from_team(team_guild, member, roster, hunt):
    HuntInviteDb.forget(hunt.id, member.id)
    on_team = team_guild.get_member(member.id)
    if on_team is None:
        await _revoke_pending(team_guild, hunt, member)
        return
    reason = f"lost {roster.name} on the hub: {hunt.name}"
    if team_guild.owner_id == member.id:
        held = {r.id for r in on_team.roles}
        roles = [r for r in [team_guild.get_role(hunt.role_id)] + role_panel.admin_roles(team_guild)
                 if r is not None and r.id in held]
        for r in roles:
            access_notes.expect(team_guild.id, member.id, r.id, "hub_role_lost")
        try:
            if roles:
                await on_team.remove_roles(*roles, reason=reason)
        except discord.HTTPException:
            for r in roles:
                access_notes.discard(team_guild.id, member.id, r.id)
            logger.exception("could not strip roles from owner %s on guild %s",
                             member.id, team_guild.id)
        await _tell_mods(team_guild, (
            f":warning: **{member.display_name}** lost **{roster.name}** on the hub, but owns "
            f"this server, so I can't remove them. I've taken their roles; transfer "
            f"ownership if they shouldn't be here."), hub=roster.guild)
        return
    access_notes.expect(team_guild.id, member.id, "kick", "hub_role_lost")
    try:
        await on_team.kick(reason=reason)
    except discord.HTTPException as exc:
        access_notes.discard(team_guild.id, member.id, "kick")
        await _tell_mods(team_guild, (
            f":warning: **{member.display_name}** lost **{roster.name}** on the hub, but I "
            f"couldn't remove them from this server: {exc.text or exc}. Remove them by hand."), hub=roster.guild)
        return
    await _tell_mods(team_guild, (
        f":door: Removed **{member.display_name}** from this server: they lost "
        f"**{roster.name}** on the hub. Giving them the role again sends a fresh invite."))


async def _revoke_pending(team_guild, hunt, member):
    """Delete any unused invite *member* was DM'd, so it can't still let them in."""
    codes = set(HuntInviteDb.pending_codes(hunt.id, member.id))
    if not codes:
        return
    try:
        for invite in await team_guild.invites():
            if invite.code in codes:
                await invite.delete(reason=f"{member.display_name} left the team: {hunt.name}")
    except discord.HTTPException:
        logger.exception("could not revoke invites for %s on guild %s", member.id, team_guild.id)
