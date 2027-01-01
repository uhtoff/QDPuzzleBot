"""The generic group commands are named "group", not "round".

The old "round" names still invoke the command (hidden aliases) but are never
shown: not by !help, not in docs/commands.md, not in the user guide.
"""
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from discord.ext import commands

from bot.cogs.puzzles import Puzzles
from bot.help_command import LEGACY_ALIASES, PuzzleHelpCommand
from tests.fake_guild import World, puzzles_cog, typed_in

ROOT = Path(__file__).resolve().parent.parent

OLD_TO_NEW = {
    "delete_round": "delete_group",
    "archive_round": "archive_group",
    "round": "new_group",
    "sync_round": "sync",
    "add_to_round": "feeds",
    "move_to_round": "feeds_only",
    "remove_from_round": "remove_from",
    "rename_round": "rename_group",
}
NEW_NAMES = ["delete_group", "archive_group", "new_group"]


def _legacy_pattern(alias):
    # "round" is also plain English, so only its command forms count:
    # !round, or round inside a help signature's [name|alias|...] list.
    if alias == "round":
        return re.compile(r"!round\b|[\[|]round[|\]]")
    return re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)")


async def _bot():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.none(),
                       help_command=PuzzleHelpCommand())
    cog = Puzzles.__new__(Puzzles)
    cog.environment = {}
    cog.priority_pins = MagicMock(seed=AsyncMock())     # cog_load reads the hunts through it
    await bot.add_cog(cog)
    return bot


async def _help_text(bot, command=None):
    """Render !help (or !help <command>) to text, without Discord."""
    hc = bot.help_command.copy()
    ctx = MagicMock()
    ctx.bot = bot
    ctx.clean_prefix = "!"
    ctx.invoked_with = "help"
    hc.context = ctx
    hc.verify_checks = False
    sent = []
    dest = MagicMock()
    dest.send = AsyncMock(side_effect=lambda page: sent.append(page))
    hc.get_destination = lambda: dest
    if command is None:
        await hc.send_bot_help(hc.get_bot_mapping())
    else:
        await hc.send_command_help(command)
    return "\n".join(sent)


def test_legacy_alias_set_is_exactly_the_old_round_names():
    assert LEGACY_ALIASES == frozenset(OLD_TO_NEW)


def test_the_live_bot_uses_the_filtering_help_command():
    from bot import bot as live_bot
    assert isinstance(live_bot.help_command, PuzzleHelpCommand)


@pytest.mark.parametrize("old, new", sorted(OLD_TO_NEW.items()))
async def test_each_old_name_still_invokes_the_new_command(old, new):
    bot = await _bot()
    cmd = bot.get_command(old)
    assert cmd is not None, old
    assert cmd.name == new
    assert bot.get_command(new) is cmd


def test_the_primary_names_are_group_names():
    assert Puzzles.delete_round.name == "delete_group"
    assert Puzzles.archive_round.name == "archive_group"
    assert Puzzles.round.name == "new_group"


def test_the_type_aliases_of_the_create_command_are_unchanged():
    assert set(Puzzles.round.aliases) >= {
        "r", "mp", "metapuzzle", "capstone", "cs", "runaround", "ra", "group", "g"}


async def test_bot_help_lists_the_new_names_and_no_legacy_ones():
    bot = await _bot()
    text = await _help_text(bot)
    for new in NEW_NAMES:
        assert re.search(rf"\b{new}\b", text), new
    for old in OLD_TO_NEW:
        assert not _legacy_pattern(old).search(text), old


@pytest.mark.parametrize("old, new", sorted(OLD_TO_NEW.items()))
async def test_command_help_shows_the_new_name_and_hides_the_legacy_alias(old, new):
    bot = await _bot()
    text = await _help_text(bot, bot.get_command(old))
    assert f"!{new}" in text or f"[{new}|" in text
    for legacy in OLD_TO_NEW:
        assert not _legacy_pattern(legacy).search(text), (old, legacy)


async def test_command_help_still_shows_visible_aliases():
    bot = await _bot()
    text = await _help_text(bot, bot.get_command("r"))
    assert "|r|" in text and "|mp|" in text and "|g]" in text
    text = await _help_text(bot, bot.get_command("delete_group"))
    assert "delete_metapuzzle" in text


@pytest.mark.parametrize("doc", ["docs/commands.md", "docs/user-guide.md"])
def test_docs_do_not_show_legacy_names(doc):
    text = (ROOT / doc).read_text()
    for old in OLD_TO_NEW:
        assert not _legacy_pattern(old).search(text), (doc, old)


async def test_new_group_creates_a_plain_group():
    cog = Puzzles.__new__(Puzzles)
    cog.environment = {}
    cog.get_hunt = MagicMock(return_value=MagicMock(id=1))
    cog.bot = MagicMock()
    cog.service = MagicMock()
    cog.service.create_tag_group = AsyncMock(return_value=(MagicMock(), None))
    cog.service.set_source_mode = AsyncMock()
    with patch("bot.core.notifier.DiscordNotifier"):
        await cog._round_impl(MagicMock(), "Bog", "new_group")
    kwargs = cog.service.create_tag_group.await_args.kwargs
    assert kwargs["round_type"] == "Group"
    assert kwargs["meta_puzzle_name"] is False  # no meta puzzle


# --- typed in a folded group's chat ------------------------------------------


def _folded_fern():
    """Fern folded into Plum: its used chat sits in Plum's category."""
    w = World()
    plum = w.group(1, "Plum")
    category = next(c for c in w.guild.categories if c.id == plum.category_id)
    fern = w.group(2, "Fern", home=category, posts=(42,))
    chat = w.guild.get_channel(fern.chat_channel_id)
    return w, plum, fern, chat


async def test_rename_group_in_a_folded_chat_renames_that_group():
    w, plum, fern, chat = _folded_fern()
    with puzzles_cog(w) as cog:
        ctx = await typed_in(w, cog, chat)
        await cog.rename_group.callback(cog, ctx, group_name="Moss")
    assert (fern.name, plum.name) == ("Moss", "Plum")
    assert chat.name == "moss-general"
    assert w.category_of(chat.id) == "Plum"       # the category keeps its name


async def test_p_in_a_folded_chat_puts_the_puzzle_in_that_group():
    w, _plum, fern, chat = _folded_fern()
    with puzzles_cog(w) as cog:
        cog.service.create_puzzle = AsyncMock()
        ctx = await typed_in(w, cog, chat)
        await cog.puzzle.callback(cog, ctx, arg="New")
        assert cog.service.create_puzzle.await_args.args[2] is fern
        assert cog.service.create_puzzle.await_args.args[3] == "New"
