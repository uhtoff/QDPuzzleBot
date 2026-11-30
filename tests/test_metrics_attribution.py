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


def test_cog_before_invoke_attributes_its_own_lookups_to_the_guild():
    from bot.cogs.puzzles import Puzzles

    ctx = MagicMock()
    ctx.channel = MagicMock(); ctx.channel.id = 10
    ctx.guild.id = 987
    ctx.message.id = 2
    bot = MagicMock(); bot.get_cog.return_value = None
    cog = Puzzles(bot)
    seen = []

    async def run():
        usage.set_current(guild=None, hunt=None)
        with patch("bot.cogs.puzzles.GuildSettingsDb") as G, \
             patch("bot.cogs.puzzles.PuzzleJsonDb") as P, \
             patch("bot.cogs.puzzles.HuntJsonDb") as H, \
             patch("bot.cogs.puzzles.TagGroupJsonDb") as T:
            def get(_gid):
                seen.append(usage.current_labels()[0])
                return MagicMock()
            G.get.side_effect = get
            G.get_channel_type.return_value = None
            P.get_by_attr.return_value = None
            H.get_by_attr.return_value = None
            T.get_by_attr.return_value = None
            cog._tag_group_for_channel = MagicMock(return_value=None)
            try:
                await cog.cog_before_invoke(ctx)
            except Exception:
                pass  # only the first lookup's attribution matters here

    asyncio.run(run())
    assert seen and seen[0] == "987"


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


class _FakeMyDb:
    """dict_cursor() whose SELECT returns ``rows_by_value[param]`` (puzzle rows
    with their hunt); INSERTs are accepted and ignored."""

    def __init__(self, rows_by_value):
        self.rows_by_value = rows_by_value

    def dict_cursor(self):
        db = self
        cur = MagicMock()
        cur.rows = []

        def execute(sql, params=()):
            cur.rows = db.rows_by_value.get(params[0], []) if sql.startswith("SELECT") else []

        cur.execute.side_effect = execute
        cur.fetchall.side_effect = lambda: cur.rows
        return cur


def _db(rows_by_value):
    return PuzzleActivityDb(mydb=_FakeMyDb(rows_by_value))


def test_add_chat_counts_one_event_per_puzzle_with_that_puzzles_hunt():
    rows = {1: [{"id": 5, "hunt_id": 3, "hunt_uid": "hh"},
                {"id": 6, "hunt_id": 4, "hunt_uid": ""}]}
    hh, other = _sample("chat", "g77", "hh"), _sample("chat", "g77", "id:4")
    stray = _sample("chat", "g77", "ctx-hunt")
    with usage.usage_context(guild="g77", hunt="ctx-hunt"):
        _db(rows).add_chat(1, datetime.datetime(2026, 1, 1))
    assert _sample("chat", "g77", "hh") == hh + 1
    assert _sample("chat", "g77", "id:4") == other + 1
    assert _sample("chat", "g77", "ctx-hunt") == stray


def test_message_in_a_non_puzzle_channel_counts_nothing():
    before = _sample("chat", "g79", "none")
    with usage.usage_context(guild="g79"):
        _db({}).add_chat(999, datetime.datetime(2026, 1, 1))
    assert _sample("chat", "g79", "none") == before


def test_mark_sheet_edited_counts_only_a_sheet_a_puzzle_owns():
    rows = {"SHEET": [{"id": 7, "hunt_id": 3, "hunt_uid": "hh"}]}
    before = _sample("sheet_edit", "g78", "hh")
    with usage.usage_context(guild="g78", hunt="hh"):
        _db(rows).mark_sheet_edited("", datetime.datetime(2026, 1, 1))
        _db(rows).mark_sheet_edited("NOT-A-PUZZLE", datetime.datetime(2026, 1, 1))
        assert _sample("sheet_edit", "g78", "hh") == before
        _db(rows).mark_sheet_edited("SHEET", datetime.datetime(2026, 1, 1))
    assert _sample("sheet_edit", "g78", "hh") == before + 1


def test_files_hunt_folders_labels_empty_uid_by_row_id():
    db = object.__new__(PuzzleActivityDb)
    rows = [
        {"id": 4, "drive_folder_id": "F4", "uid": "", "guild_snowflake": 111},
        {"id": 5, "drive_folder_id": "F5", "uid": "abc", "guild_snowflake": 222},
    ]
    with patch.object(PuzzleActivityDb, "_fetch_all", return_value=rows):
        assert db.files_hunt_folders() == [(4, "F4", 111, "id:4"), (5, "F5", 222, "abc")]
