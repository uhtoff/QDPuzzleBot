"""Phase B: WebNotifier — registers board-push as a Notifier sink.

Imported by bot/web/__init__.py at app startup and added to the service's
CompositeNotifier so bang-command mutations reach the dashboard without
importing bot.web.* from bot.core.*.
"""
import logging

from bot.core.notifier import Notifier
from . import data, events

logger = logging.getLogger(__name__)


class WebNotifier(Notifier):
    """Emits board-invalidation events via events.publish; all other methods are no-ops."""

    async def board_changed(self, hunt=None, solved=None) -> None:
        """Publish the board event. `solved` (notifier.solved_note) is carried
        on it when the change is a puzzle entering solved: open dashboards toast
        its line from this one event, with no request of their own."""
        if hunt is None:
            return
        try:
            # hunt.guild_id is the `guilds` row id (an FK), not the Discord
            # snowflake — the ws_activity membership filter (api.py) matches on
            # the snowflake, so publishing the row id makes every board push
            # silently fail to reach any connected dashboard.
            guilds_map = await data.get_guilds_map()
            guild_snowflake = guilds_map.get(hunt.guild_id, {}).get("guild_snowflake")
            event = {
                "type": "board", "uid": hunt.uid,
                "guild_id": int(guild_snowflake) if guild_snowflake else None,
            }
            if solved:
                event["solved"] = solved
            events.publish(event)
        except Exception:
            logger.exception("WebNotifier.board_changed: failed to publish board event")

    async def sheet_moved(self, hunt, puzzle_ids) -> None:
        """These puzzles' sheets have a new address: the chat extension looks
        their open tabs up again (/api/puzzles/by-sheet answers the old address
        with the new one). Gated like "board": whoever may see the hunt."""
        if hunt is None or not puzzle_ids:
            return
        try:
            guilds_map = await data.get_guilds_map()
            guild_snowflake = guilds_map.get(hunt.guild_id, {}).get("guild_snowflake")
            events.publish({
                "type": "sheet_moved", "uid": hunt.uid,
                "guild_id": int(guild_snowflake) if guild_snowflake else None,
                "puzzles": [int(p) for p in puzzle_ids],
            })
        except Exception:
            logger.exception("WebNotifier.sheet_moved: failed to publish")

    async def welcome(self, guild=None, hunt=None, tag_group=None, puzzle=None, channel=None) -> None:
        return None

    async def refresh_info(self, guild=None, hunt=None, puzzle=None) -> None:
        return None

    async def refresh_group_info(self, guild=None, hunt=None, tag_group=None) -> None:
        return None

    async def feeder_answer_changed(self, guild=None, puzzle=None, targets=None,
                                    kind=None, old=None, new=None, *, answer=None) -> None:
        return None

    async def answer_written(self, guild=None, hunt=None, puzzle=None, *, was_solved=False,
                             mode="", origin="", prev_solution="", note=None, send=None,
                             defer_archive=False) -> None:
        return None

    async def archive_solved_mini(self, guild=None, puzzle=None) -> None:
        return None
