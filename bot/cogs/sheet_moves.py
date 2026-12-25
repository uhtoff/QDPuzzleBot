"""The worker for tab moves that wait (sheet engine stage 0).

Once a minute, work through the sheet_moves rows that are due. Two kinds: a
solved puzzle's tab going to the hunt's solved spreadsheet 15 minutes after the
solve (bot/core/sheet_moves.py; PuzzleService.apply_due_solve_move), and a stub
left where a tab used to be, removed an hour after the move (stage 3;
PuzzleService.apply_due_stub). A stub row is also due while the move that left
it has old tabs still to remove: the worker finishes that within a tick. A kind
this version does not know is left alone for the version that does.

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
            kind = row.get("kind")
            if kind not in (sheet_moves.SOLVE, sheet_moves.STUB):
                continue
            worked += 1
            try:
                if kind == sheet_moves.STUB:
                    # A stub outlives its puzzle (puzzle_id is then None; the
                    # rows of deleted puzzles share that one lock).
                    async with puzzle_lock(row["puzzle_id"]):
                        # Read again under the lock: the move that wrote the
                        # row may have been finishing it while we waited.
                        fresh = await asyncio.to_thread(SheetMovesDb.get, row["id"])
                        if (fresh is not None and fresh.get("done_at") is None
                                and fresh.get("cancelled_at") is None):
                            await service.apply_due_stub(fresh, now)
                    continue
                if row.get("puzzle_id") is None:
                    # Its puzzle was deleted: there is no tab to move.
                    await asyncio.to_thread(SheetMovesDb.mark_cancelled, row["id"], now)
                    continue
                moved = None
                async with puzzle_lock(row["puzzle_id"]):
                    # Read again under the lock, as a stub row is: an unsolve
                    # may have cancelled this row while we waited for it, and a
                    # solve since then has a row of its own with its own wait.
                    fresh = await asyncio.to_thread(SheetMovesDb.get, row["id"])
                    if (fresh is not None and fresh.get("done_at") is None
                            and fresh.get("cancelled_at") is None):
                        moved = await service.apply_due_solve_move(fresh, now)
                if moved is not None:
                    await service.after_solve_move(moved)
            except Exception:
                logger.exception("Sheet move %s failed", row.get("id"))
        return worked


async def setup(bot):
    await bot.add_cog(SheetMoves(bot))
