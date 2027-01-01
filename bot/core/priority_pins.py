"""Keeps the priority on pinned messages right.

One change (a meta raised, a tag, a solve) can change what dozens of puzzles show,
and none of them is written to (bot/core/priority.py). So after any board change the
hunt's priorities are worked out again, and the pins of the puzzles that now show
something else are refreshed.
"""
import asyncio
import logging
from typing import TYPE_CHECKING

from bot.core import voice
from bot.core.constants import PRIORITY_SOLVED
from bot.core.priority_facts import hunt_priorities
from bot.store import HuntJsonDb, PuzzleJsonDb

if TYPE_CHECKING:
    from discord.ext.commands import AutoShardedBot, Bot

logger = logging.getLogger(__name__)

#: How long changes are left to gather before the pins are looked at.
WAIT_SECONDS = 4.0


def _shown(hunt_id: int) -> dict[int, str]:
    return {pid: s.priority for pid, s in hunt_priorities(hunt_id).puzzles.items()}


class PriorityPins:
    def __init__(self, bot: "Bot | AutoShardedBot", wait: float = WAIT_SECONDS):
        self.bot = bot
        self.wait = wait
        self._seen: dict[int, dict[int, str]] = {}      # hunt id -> what its pins show
        self._again: set[int] = set()                   # hunts changed since their last look
        self._running: dict[int, asyncio.Task] = {}

    async def seed(self) -> None:
        """Note what every active hunt's puzzles show now, at start-up, before
        anything can change them: a later change is only seen against something.
        A hunt already noted is left alone. Never raises."""
        try:
            hunts = await asyncio.to_thread(HuntJsonDb.get_all_active_with_guild)
        except Exception:
            logger.exception("could not note the hunts' priorities")
            return
        for hunt, _ in hunts:
            try:
                if hunt.id not in self._seen:
                    shown = await asyncio.to_thread(_shown, hunt.id)
                    self._seen.setdefault(hunt.id, shown)
            except Exception:
                logger.exception("could not note the priorities of hunt %s", hunt.id)

    def board_changed(self, hunt) -> None:
        """Look at the hunt's pins in a moment. Never waits, never raises."""
        hunt_id = getattr(hunt, "id", None)
        if not isinstance(hunt_id, int):
            return
        self._again.add(hunt_id)
        if hunt_id not in self._running:
            task = asyncio.get_running_loop().create_task(self._run(hunt_id))
            self._running[hunt_id] = task

    async def _run(self, hunt_id: int) -> None:
        try:
            await self.bot.wait_until_ready()       # the pins are read from its channels
            while hunt_id in self._again:
                await asyncio.sleep(self.wait)
                self._again.discard(hunt_id)
                await self._refresh(hunt_id)
        except Exception:
            logger.exception("could not refresh the priorities on hunt %s's pins", hunt_id)
        finally:
            self._running.pop(hunt_id, None)

    async def _refresh(self, hunt_id: int) -> None:
        before = self._seen.get(hunt_id)
        now = await asyncio.to_thread(_shown, hunt_id)
        self._seen[hunt_id] = now
        if before is None:
            return
        # A new puzzle's pin has just been written, and so has that of one that was
        # solved or reopened.
        changed = [pid for pid, priority in now.items()
                   if before.get(pid, priority) != priority
                   and PRIORITY_SOLVED not in (priority, before[pid])]
        if not changed:
            return
        hunt = HuntJsonDb.get_by_attr(id=hunt_id)
        guild = voice._guild_for_hunt(self.bot, hunt) if hunt is not None else None
        if guild is None:
            return
        for pid in changed:
            puzzle = PuzzleJsonDb.get_by_attr(id=pid)
            if puzzle is not None:
                await voice.refresh_pin(self.bot, guild, hunt, puzzle)
