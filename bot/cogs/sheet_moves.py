"""The worker for tab moves that wait (sheet engine stage 0).

Once a minute, work through the sheet_moves rows that are due. Today there is
one kind: a solved puzzle's tab going to the hunt's solved spreadsheet 15
minutes after the solve (bot/core/sheet_moves.py; PuzzleService.
apply_due_solve_move). Later stages add kinds; a kind this version does not
know is left alone for the version that does.

The rows are saved, so a restart loses nothing (every push restarts the bot):
the first tick after the bot is ready is the start-up run. Each row is worked
under its puzzle's lock, as a solve or unsolve is, and the follow-ups run after
the lock is released (they take the minis' locks). One row failing never stops
the rest, and nothing here may break the bot or stop the loop.
"""
import asyncio
import datetime
import logging

from discord.ext import commands, tasks

from bot.core import sheet_moves
from bot.core.locks import puzzle_lock
from bot.store import SheetMovesDb

logger = logging.getLogger(__name__)

TICK_MINUTES = 1


class SheetMoves(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.tick.start()

    async def cog_unload(self):
        self.tick.cancel()

    @tasks.loop(minutes=TICK_MINUTES)
    async def tick(self):
        try:
            await self.run_once(datetime.datetime.now(datetime.timezone.utc))
        except Exception:
            logger.exception("Sheet moves tick failed")

    @tick.before_loop
    async def _wait_ready(self):
        await self.bot.wait_until_ready()

    async def run_once(self, now: datetime.datetime) -> int:
        """Work every due row once. Returns how many rows were worked (a row of
        a kind this version does not know is not counted)."""
        puzzles = self.bot.get_cog("Puzzles")
        if puzzles is None:
            return 0
        service = puzzles.service
        rows = await asyncio.to_thread(SheetMovesDb.due, now)
        worked = 0
        for row in rows:
            if row.get("kind") != sheet_moves.SOLVE:
                continue
            worked += 1
            try:
                async with puzzle_lock(row["puzzle_id"]):
                    moved = await service.apply_due_solve_move(row, now)
                if moved is not None:
                    await service.after_solve_move(moved)
            except Exception:
                logger.exception("Sheet move %s failed", row.get("id"))
        return worked


async def setup(bot):
    await bot.add_cog(SheetMoves(bot))
