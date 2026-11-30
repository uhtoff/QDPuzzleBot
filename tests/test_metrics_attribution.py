"""Bang-command / background-loop attribution and activity-event counting."""
import asyncio
import datetime
from unittest.mock import MagicMock, patch

from bot.cogs.sheet_activity import SheetActivity
from bot.core import metrics, usage
from bot.store.mysqldb import MySQLPuzzleActivityDb as PuzzleActivityDb


def _sample(kind, guild, hunt):
    return metrics.ACTIVITY_EVENTS.labels(guild=guild, hunt=hunt, kind=kind)._value.get()


def test_cog_before_invoke_sets_guild_and_hunt():
    from bot.cogs.puzzles import Puzzles

    hunt = MagicMock(); hunt.uid = "huntuid"; hunt.id = 5
    puzzle = MagicMock(); puzzle.hunt_id = 5
    ctx = MagicMock()
    ctx.channel = MagicMock(); ctx.channel.id = 10
    ctx.guild.id = 987
    ctx.message.id = 1
    bot = MagicMock(); bot.get_cog.return_value = None
    cog = Puzzles(bot)

    async def run():
        with patch("bot.cogs.puzzles.GuildSettingsDb") as G, \
             patch("bot.cogs.puzzles.PuzzleJsonDb") as P, \
             patch("bot.cogs.puzzles.HuntJsonDb") as H, \
             patch("bot.cogs.puzzles.TagGroupJsonDb") as T:
            G.get.return_value = MagicMock()
            G.get_channel_type.side_effect = lambda cid: "Puzzle" if cid == 10 else None
            P.get_by_attr.return_value = puzzle
            H.get_by_attr.return_value = hunt
            T.get_by_attr.return_value = None
            cog._tag_group_for_channel = MagicMock(return_value=None)
            await cog.cog_before_invoke(ctx)
        return usage.current_labels()

    assert asyncio.run(run()) == ("987", "huntuid")


def test_global_hook_sets_guild_and_keeps_hunt():
    from bot import _label_command_guild

    ctx = MagicMock(); ctx.guild.id = 42

    async def run():
        usage.set_current(guild=1, hunt="h")
        await _label_command_guild(ctx)
        return usage.current_labels()

    assert asyncio.run(run()) == ("42", "h")


def test_global_hook_ignores_dms():
    from bot import _label_command_guild

    ctx = MagicMock(); ctx.guild = None

    async def run():
        await _label_command_guild(ctx)
        return usage.current_labels()

    assert asyncio.run(run()) == ("none", "none")


def test_sheet_activity_iteration_labels_each_hunt():
    seen = []

    class Sheets:
        async def list_modified_since(self, folder_id, since):
            seen.append(usage.current_labels())
            return []

    bot = MagicMock(); bot.get_cog.return_value = Sheets()
    db = MagicMock()
    db.files_hunt_folders.return_value = [(1, "F1", 111, "uid1"), (2, "F2", 222, "uid2")]
    cog = SheetActivity(bot)
    now = datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc)
    with patch("bot.cogs.sheet_activity.SheetActivityDb", db):
        asyncio.run(cog.poll_once(now))
    assert seen == [("111", "uid1"), ("222", "uid2")]


def test_labels_do_not_leak_out_of_hunt_iteration():
    async def run():
        with usage.usage_context(guild=1, hunt="x"):
            pass
        return usage.current_labels()

    assert asyncio.run(run()) == ("none", "none")


def test_loop_without_labels_after_labelled_command_is_unlabelled():
    async def command():
        usage.set_current(guild=5, hunt="cmdhunt")

    async def loop_iteration():
        return usage.current_labels()

    async def main():
        # Separate tasks, as discord.py runs a command and a tasks.loop.
        await asyncio.create_task(command())
        return await asyncio.create_task(loop_iteration())

    assert asyncio.run(main()) == ("none", "none")


def _db():
    db = PuzzleActivityDb.__new__(PuzzleActivityDb)
    db._bump = MagicMock()
    return db


def test_add_chat_counts_activity_event():
    before = _sample("chat", "g77", "hh")
    with usage.usage_context(guild="g77", hunt="hh"):
        _db().add_chat(1, datetime.datetime(2026, 1, 1))
    assert _sample("chat", "g77", "hh") == before + 1


def test_mark_sheet_edited_counts_only_past_empty_guard():
    before = _sample("sheet_edit", "g78", "hh")
    with usage.usage_context(guild="g78", hunt="hh"):
        _db().mark_sheet_edited("", datetime.datetime(2026, 1, 1))
        assert _sample("sheet_edit", "g78", "hh") == before
        _db().mark_sheet_edited("SHEET", datetime.datetime(2026, 1, 1))
    assert _sample("sheet_edit", "g78", "hh") == before + 1
