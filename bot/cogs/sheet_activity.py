"""Sheet-edit activity for files-mode hunts (the dashboard sparkline's orange marks).

Every 5 minutes, list each live files-mode hunt's Drive folder for spreadsheets
modified in the last 10 minutes -- one Drive call per hunt, never per puzzle --
and mark the edit's slot for the puzzle that owns the file. Edits whose last
modifier is the bot's own service account are ignored (solve tidy-up, headers,
roll-ups); anonymous "anyone with the link" editors count. The 10-minute window
overlaps the 5-minute tick so a slow or skipped tick loses nothing, and marking a
slot is idempotent. The Solved folder is not polled: solved puzzles have no
sparkline.

The same edited files are also checked for tabs solvers added, deleted or
renamed by hand, which keep the puzzle's extra sheets in step (sync_tabs; the
rules are bot/core/file_tabs.py). One Sheets read per edited file, never per
puzzle.
"""
import asyncio
import datetime
import logging

from discord.ext import commands, tasks

from bot.core import usage
from bot.store import SheetActivityDb, SheetFilesDb

logger = logging.getLogger(__name__)

POLL_MINUTES = 5
LOOK_BACK = datetime.timedelta(minutes=10)
_SPREADSHEET = "application/vnd.google-apps.spreadsheet"


class SheetActivity(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.poll.start()

    async def cog_unload(self):
        self.poll.cancel()

    @tasks.loop(minutes=POLL_MINUTES)
    async def poll(self):
        try:
            await self.poll_once(datetime.datetime.now(datetime.timezone.utc))
        except Exception:
            # Activity tracking must never break the bot, nor stop the loop.
            logger.exception("Sheet activity poll failed")

    @poll.before_loop
    async def _wait_ready(self):
        await self.bot.wait_until_ready()

    async def poll_once(self, now: datetime.datetime) -> None:
        puzzles = self.bot.get_cog("Puzzles")   # None: tab sync is skipped
        sheets = self.bot.get_cog("GoogleSheets")
        if sheets is None:
            return
        folders = await asyncio.to_thread(SheetActivityDb.hunts_with_folders)
        for hunt_id, folder_id, guild_snowflake, hunt_uid in folders:
            with usage.usage_context(guild=guild_snowflake, hunt=hunt_uid):
                try:
                    files = await sheets.list_modified_since(folder_id, now - LOOK_BACK)
                    for f in files:
                        if f.get("mimeType") != _SPREADSHEET:
                            continue
                        if (f.get("lastModifyingUser") or {}).get("me"):
                            continue  # the bot's own edit
                        edited_at = datetime.datetime.fromisoformat(f["modifiedTime"])
                        # A group's file: the edit is the file's, shown against
                        # the group, not against every puzzle with a tab in it
                        # (Drive reports edits per file). Its tabs are not any
                        # one puzzle's extra sheets either (rule 7).
                        if await asyncio.to_thread(SheetFilesDb.mark_edited, f["id"], edited_at):
                            continue
                        await asyncio.to_thread(
                            SheetActivityDb.mark_sheet_edited, f["id"], edited_at)
                        if puzzles is None:
                            continue
                        try:
                            await self.sync_tabs(puzzles, sheets, hunt_id, guild_snowflake,
                                                 f["id"])
                        except Exception:
                            logger.exception("Tab sync failed for file %s", f["id"])
                except Exception:
                    logger.exception("Sheet activity poll failed for hunt %s", hunt_id)

    async def sync_tabs(self, cog, sheets, hunt_id, guild_snowflake, file_id) -> None:
        """Register, drop or retitle the extra sheets of the puzzle owning
        *file_id* to match the file's tabs (PuzzleService.sync_file_tabs)."""
        from bot.core.locks import puzzles_lock
        from bot.store import HuntJsonDb, PuzzleJsonDb
        owner = await asyncio.to_thread(PuzzleJsonDb.get_file_owner, file_id)
        if owner is None or owner.hunt_id != hunt_id:
            return  # e.g. the hunt's reference spreadsheet
        if owner.shared_file is True:
            # A group's file: a tab a solver adds there is the group's, not
            # any one puzzle's extra sheet (13 December rule 7).
            return
        # A mini's !add_sheet holds only the mini's lock but makes its tab in
        # this file, so the minis' locks are held too.
        minis = await asyncio.to_thread(PuzzleJsonDb.get_minis, owner.id)
        async with puzzles_lock([owner.id, *(m.id for m in minis)]):
            # Re-read under the lock: an !add_sheet may have just committed.
            owner = await asyncio.to_thread(PuzzleJsonDb.get_file_owner, file_id)
            if owner is None or not owner.google_page_id:
                return  # still being created: its template tabs are not solvers'
            listing = await sheets.sheet_list(file_id)
            tabs = [(str(t["properties"]["sheetId"]), t["properties"]["title"])
                    for t in listing.get("sheets", [])]
            hidden = {str(t["properties"]["sheetId"]) for t in listing.get("sheets", [])
                      if t["properties"].get("hidden")}
            hunt = await asyncio.to_thread(HuntJsonDb.get_by_attr, id=hunt_id)
            guild = self.bot.get_guild(int(guild_snowflake)) if guild_snowflake else None
            await cog.service.sync_file_tabs(guild, hunt, owner, file_id, tabs, hidden=hidden)


async def setup(bot):
    await bot.add_cog(SheetActivity(bot))
