"""Listeners for team servers (slice 4): grant the team role on arrival, DM an
invite when someone is given a hunt's hub role, and remove them from the team
server when they lose it. The logic lives in bot/core/team_invites.py; these only
route the events, and never let an error escape into discord.py's event loop."""
import logging

from discord.ext import commands

from bot.core import access_log, drive_sharing, startup_check, team_invites

logger = logging.getLogger(__name__)


class TeamServers(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._checked = False

    @commands.Cog.listener()
    async def on_ready(self):
        if self._checked:
            return
        self._checked = True
        try:
            await startup_check.run(self.bot)
        except Exception:
            logger.exception("startup team-server check failed")
        # Member lists are loaded by now (on_ready waits for them). Scheduled,
        # not awaited: it may call Drive, with retries.
        drive_sharing.schedule_reconcile_active_hunts(self.bot)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        try:
            await team_invites.on_join(self.bot, member)
        except Exception:
            logger.exception("team-server arrival failed for member %s", getattr(member, "id", "?"))
        try:
            await access_log.on_arrived(self.bot, member)
        except Exception:
            logger.exception("access-log arrival failed for member %s", getattr(member, "id", "?"))
        # Scheduled, not awaited: Drive calls retry with backoff and must not
        # hold up this listener.
        drive_sharing.schedule_member_join(self.bot, member)

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        try:
            await access_log.on_departed(self.bot, member)
        except Exception:
            logger.exception("access-log departure failed for member %s", getattr(member, "id", "?"))
        drive_sharing.schedule_member_remove(self.bot, member)

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        added = {r.id for r in after.roles} - {r.id for r in before.roles}
        removed = {r.id for r in before.roles} - {r.id for r in after.roles}
        if added or removed:
            try:
                await access_log.on_roles_changed(self.bot, before, after)
            except Exception:
                logger.exception("access-log role change failed for member %s", getattr(after, "id", "?"))
            # Scheduled, not awaited: a slow Drive revoke must not delay the
            # team-server kick / invite below.
            drive_sharing.schedule_member_roles_changed(self.bot, before, after, added, removed)
        if removed:
            try:
                await team_invites.on_hub_roles_removed(self.bot, after, removed)
            except Exception:
                logger.exception("team-leaving check failed for member %s", getattr(after, "id", "?"))
        # Last: an invite DM may wait its turn for minutes.
        if added:
            try:
                await team_invites.on_hub_roles_added(self.bot, after, added)
            except Exception:
                logger.exception("late-joiner invite failed for member %s", getattr(after, "id", "?"))


async def setup(bot):
    await bot.add_cog(TeamServers(bot))
