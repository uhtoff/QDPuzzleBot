"""The hub's emoji for its team servers: the pinned list, the fill, the copy,
and the commands (bot/core/setup_emoji.py). Discord is mocked throughout."""
import asyncio
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.puzzles import Puzzles
from bot.core import server_setup, setup_emoji
from bot.store import GuildSettings
from tests.conftest import make_cog, make_ctx

REAL_SCHEDULE_COPY = setup_emoji.schedule_copy   # conftest replaces it in every test


def _emoji(name, eid, *, day=1, animated=False):
    e = MagicMock()
    e.name = name
    e.id = eid
    e.animated = animated
    e.created_at = datetime.datetime(2026, 1, day, tzinfo=datetime.timezone.utc)
    e.read = AsyncMock(return_value=b"png:" + name.encode())
    e.delete = AsyncMock()
    e.edit = AsyncMock()
    return e


def _guild(emojis, *, name="Team Server", gid=5, limit=50):
    g = MagicMock()
    g.id = gid
    g.name = name
    g.emojis = list(emojis)
    g.emoji_limit = limit
    g.create_custom_emoji = AsyncMock()
    g.delete_emoji = AsyncMock()
    return g


def _hub(emojis):
    return _guild(emojis, name="Hub", gid=1)


def _bot():
    bot = MagicMock()
    bot.http.get_from_cdn = AsyncMock(return_value=b"gif-bytes")
    return bot


def _made(guild):
    return [c.kwargs["name"] for c in guild.create_custom_emoji.await_args_list]


def _own(n, *, animated=False, start=9000):
    """*n* emoji the team added themselves."""
    return [_emoji(f"own{i}", start + i, animated=animated) for i in range(n)]


def _http_error(cls=discord.HTTPException, status=400, code=50035, message="Invalid Form Body"):
    return cls(MagicMock(status=status, reason="nope"), {"code": code, "message": message})


# ------------------------------------------------------------- the stored list

DEFAULT = ["backsolved", "solved", "presolved", "skipped", "what", "QD", "adat",
           "MATE", "MATELove", "MATEConfuzzled", "MateShocked", "MATEEmbarrassed",
           "MATEConfused", "happybean", "captainpi", "rock_lobster", "spring"]


def test_a_hub_that_never_set_a_list_pins_the_default_seventeen_in_order():
    assert setup_emoji.names(GuildSettings()) == DEFAULT
    assert setup_emoji.fill(GuildSettings()) == 40


def test_a_cleared_list_is_empty_not_the_default():
    assert setup_emoji.names(GuildSettings(setup_emoji="")) == []


def test_stored_list_keeps_its_order_and_case():
    settings = GuildSettings(setup_emoji=setup_emoji.stored(["QD", "what", "solved"]))
    assert setup_emoji.names(settings) == ["QD", "what", "solved"]


def test_parse_takes_commas_spaces_and_colons_and_drops_repeats():
    assert setup_emoji.parse(" :solved:, QD  what,solved ,") == ["solved", "QD", "what"]
    assert setup_emoji.parse("") == []


@pytest.mark.parametrize("value, expected", [
    ("40", 40), (" 0 ", 0), (50, 50), ("51", None), (-1, None), ("-1", None),
    ("4.5", None), (4.5, None), ("", None), ("lots", None), (True, None), (None, None),
])
def test_parse_fill_is_a_whole_number_from_0_to_50(value, expected):
    assert setup_emoji.parse_fill(value) == expected


# ------------------------------------------------------------------ pinned

async def test_pinned_are_copied_in_list_order_with_their_own_pictures_skipping_names_already_here():
    hub = _hub([_emoji("a", 1), _emoji("b", 2), _emoji("c", 3)])
    team = _guild([_emoji("a", 77)])

    report = await setup_emoji.copy(_bot(), hub, team, ["c", "a", "b"], 0)

    calls = team.create_custom_emoji.await_args_list
    assert [(c.kwargs["name"], c.kwargs["image"]) for c in calls] == [
        ("c", b"png:c"), ("b", b"png:b")]
    assert report.copied == ["c", "b"]
    assert report.present == ["a"]
    assert report.failed == []
    assert report.still == 3


async def test_one_failing_emoji_does_not_stop_the_rest_and_is_in_the_summary():
    hub = _hub([_emoji("x", 1), _emoji("y", 2), _emoji("z", 3)])
    team = _guild([])
    team.create_custom_emoji.side_effect = [None, _http_error(), None]

    report = await setup_emoji.copy(_bot(), hub, team, ["x", "y", "z"], 0)

    assert _made(team) == ["x", "y", "z"]
    assert report.copied == ["x", "z"]
    assert report.failed == [("y", "Discord refused it (Invalid Form Body)")]
    lines = setup_emoji.summary_lines(report, "Hub")
    assert lines[0] == "Copied 2 pinned emoji from Hub: `x`, `z`."
    assert "Not copied: `y` (Discord refused it (Invalid Form Body))." in lines
    assert lines[-1] == "This server now has 2 emoji."


async def test_a_pinned_name_the_hub_no_longer_has_is_reported_and_the_rest_copied():
    hub = _hub([_emoji("solved", 1)])
    team = _guild([])

    report = await setup_emoji.copy(_bot(), hub, team, ["gone", "solved"], 0)

    assert _made(team) == ["solved"]
    assert report.failed == [("gone", "Hub has no emoji with that name")]


async def test_a_name_differing_only_in_case_is_a_different_emoji():
    # Discord allows `MATE` and `mate` side by side; neither stands in for the other.
    hub = _hub([_emoji("MATE", 1), _emoji("Solved", 2)])
    team = _guild([_emoji("mate", 70)])

    report = await setup_emoji.copy(_bot(), hub, team, ["MATE", "solved"], 0)

    assert _made(team) == ["MATE"]          # the team's `mate` does not count as having it
    assert report.present == []
    assert report.failed == [("solved", "Hub has no emoji with that name")]
    assert setup_emoji.missing(hub, ["mate", "MATE", "solved"]) == ["mate", "solved"]


async def test_a_refused_permission_is_a_failure_per_pinned_emoji_naming_the_permission():
    hub = _hub([_emoji("a", 1), _emoji("b", 2)])
    team = _guild([])
    team.create_custom_emoji.side_effect = _http_error(
        discord.Forbidden, status=403, code=50013, message="Missing Permissions")

    report = await setup_emoji.copy(_bot(), hub, team, ["a", "b"], 0)

    assert [name for name, _ in report.failed] == ["a", "b"]
    assert all("**Create Expressions**" in reason for _, reason in report.failed)
    assert report.copied == []


async def test_full_slots_are_reported_without_asking_discord():
    hub = _hub([_emoji("a", 1)])
    team = _guild(_own(50), limit=50)

    report = await setup_emoji.copy(_bot(), hub, team, ["a"], 40)

    team.create_custom_emoji.assert_not_awaited()
    assert report.failed == [("a", "this server's emoji slots are full")]


async def test_a_rate_limit_wait_gives_up_and_tries_no_more():
    hub = _hub([_emoji("a", 1), _emoji("b", 2), _emoji("f", 3)])
    team = _guild([])

    async def hang(**kw):
        await asyncio.sleep(3600)

    team.create_custom_emoji.side_effect = hang
    with patch.object(setup_emoji, "CREATE_TIMEOUT", 0.01):
        report = await setup_emoji.copy(_bot(), hub, team, ["a", "b"], 40)

    assert team.create_custom_emoji.await_count == 1
    assert report.failed == [("a", setup_emoji.RATE_LIMITED), ("b", setup_emoji.RATE_LIMITED)]
    assert report.fill_stopped == setup_emoji.RATE_LIMITED
    assert report.filled == 0


# -------------------------------------------------------------------- fill

async def test_fill_takes_the_hubs_newest_first_after_the_pinned():
    # Given out of creation order, and not in name order either.
    hub = _hub([_emoji("old", 10, day=1), _emoji("pin", 11, day=2),
                _emoji("newest", 12, day=9), _emoji("mid", 13, day=5)])
    team = _guild([])

    report = await setup_emoji.copy(_bot(), hub, team, ["pin"], 3)

    assert _made(team) == ["pin", "newest", "mid"]
    assert (report.copied, report.filled, report.still) == (["pin"], 2, 3)


async def test_fill_stops_at_exactly_the_number_counting_the_teams_own_still_emoji():
    hub = _hub([_emoji("pin", 1)] + [_emoji(f"h{i}", 100 + i, day=1 + i) for i in range(5)])
    team = _guild(_own(37) + _own(3, animated=True, start=8000))

    report = await setup_emoji.copy(_bot(), hub, team, ["pin"], 40)

    # 37 of the team's + pin = 38, so two more: the two newest.
    assert _made(team) == ["pin", "h4", "h3"]
    assert (report.filled, report.still, report.animated) == (2, 40, 3)
    assert "Filled in 2 more of Hub's newest emoji." in setup_emoji.summary_lines(report, "Hub")
    assert setup_emoji.summary_lines(report, "Hub")[-1] == (
        "This server now has 40 emoji and 3 animated.")


async def test_pinned_are_copied_even_when_the_server_is_already_at_the_number():
    hub = _hub([_emoji("p1", 1), _emoji("p2", 2), _emoji("extra", 3, day=9)])
    team = _guild(_own(40))

    report = await setup_emoji.copy(_bot(), hub, team, ["p1", "p2"], 40)

    assert _made(team) == ["p1", "p2"]
    assert (report.filled, report.still) == (0, 42)
    assert ("The server already has 42 emoji; none added beyond the pinned ones."
            in setup_emoji.summary_lines(report, "Hub"))


async def test_an_animated_hub_emoji_is_skipped_by_the_fill():
    hub = _hub([_emoji("dance", 20, day=9, animated=True), _emoji("still", 21, day=1)])
    team = _guild([])

    report = await setup_emoji.copy(_bot(), hub, team, [], 40)

    assert _made(team) == ["still"]
    assert (report.filled, report.animated) == (1, 0)


async def test_an_animated_emoji_is_copied_when_pinned_as_a_gif_and_is_not_counted_in_the_fill():
    hub = _hub([_emoji("dance", 20, day=9, animated=True), _emoji("s1", 21, day=2),
                _emoji("s2", 22, day=1)])
    team = _guild([])
    bot = _bot()

    report = await setup_emoji.copy(bot, hub, team, ["dance"], 1)

    calls = team.create_custom_emoji.await_args_list
    assert [(c.kwargs["name"], c.kwargs["image"]) for c in calls] == [
        ("dance", b"gif-bytes"), ("s1", b"png:s1")]
    bot.http.get_from_cdn.assert_awaited_once_with("https://cdn.discordapp.com/emojis/20.gif")
    assert (report.copied, report.filled, report.still, report.animated) == (["dance"], 1, 1, 1)


async def test_a_fill_of_0_copies_the_pinned_only():
    hub = _hub([_emoji("pin", 1), _emoji("other", 2, day=9)])
    team = _guild([])

    report = await setup_emoji.copy(_bot(), hub, team, ["pin"], 0)

    assert _made(team) == ["pin"]
    lines = setup_emoji.summary_lines(report, "Hub")
    assert lines == ["Copied 1 pinned emoji from Hub: `pin`.", "This server now has 1 emoji."]


async def test_a_name_already_on_the_server_is_never_replaced_or_deleted():
    hub = _hub([_emoji("solved", 1), _emoji("what", 2, day=9), _emoji("next", 3, day=8)])
    mine_solved, mine_what = _emoji("solved", 71), _emoji("what", 72)
    team = _guild([mine_solved, mine_what])

    report = await setup_emoji.copy(_bot(), hub, team, ["solved"], 40)

    # `solved` is pinned and `what` is the fill's newest: both names are here already.
    assert _made(team) == ["next"]
    assert report.present == ["solved"]
    team.delete_emoji.assert_not_awaited()
    for mine in (mine_solved, mine_what):
        mine.delete.assert_not_awaited()
        mine.edit.assert_not_awaited()


async def test_a_failed_fill_emoji_is_named_and_the_fill_goes_on_to_the_next():
    hub = _hub([_emoji("n1", 1, day=9), _emoji("n2", 2, day=8), _emoji("n3", 3, day=7)])
    team = _guild([])
    team.create_custom_emoji.side_effect = [_http_error(), None, None]

    report = await setup_emoji.copy(_bot(), hub, team, [], 2)

    assert _made(team) == ["n1", "n2", "n3"]
    assert (report.filled, report.still) == (2, 2)
    assert [name for name, _ in report.failed] == ["n1"]


async def test_the_copy_never_raises_when_the_hub_cannot_be_read():
    hub = MagicMock()   # .emojis is not a list
    hub.name = "Hub"
    report = await setup_emoji.copy(_bot(), hub, _guild([]), ["a"], 40)
    assert [name for name, _ in report.failed] == ["a"]


# --------------------------------------------------- copy_from_hub and setup

async def test_copy_from_hub_uses_the_hubs_list_and_number():
    hub = _hub([_emoji("QD", 1), _emoji("new", 2, day=9), _emoji("older", 3, day=3)])
    team = _guild([])
    row = GuildSettings(setup_emoji="QD", setup_emoji_fill=2)

    lines = await setup_emoji.copy_from_hub(_bot(), hub, team, row)

    assert _made(team) == ["QD", "new"]
    assert lines == ["Copied 1 pinned emoji from Hub: `QD`.",
                     "Filled in 1 more of Hub's newest emoji.",
                     "This server now has 2 emoji."]


async def test_a_second_copy_to_the_same_server_while_one_runs_is_refused():
    hub, team = _hub([_emoji("a", 1)]), _guild([])
    gate = asyncio.Event()

    async def slow(**kw):
        await gate.wait()

    team.create_custom_emoji.side_effect = slow
    first = asyncio.create_task(
        setup_emoji.copy_from_hub(_bot(), hub, team, GuildSettings(setup_emoji="a")))
    await asyncio.sleep(0)
    second = await setup_emoji.copy_from_hub(_bot(), hub, team, GuildSettings(setup_emoji="a"))
    gate.set()
    await first

    assert second == [setup_emoji.ALREADY_COPYING]
    assert team.create_custom_emoji.await_count == 1
    assert team.id not in setup_emoji._COPYING


async def test_the_background_copy_posts_its_summary_in_the_channel():
    hub, team = _hub([_emoji("a", 1)]), _guild([])
    channel = MagicMock()
    channel.send = AsyncMock()

    REAL_SCHEDULE_COPY(_bot(), hub, team, GuildSettings(setup_emoji="a", setup_emoji_fill=0),
                       channel)
    await asyncio.gather(*setup_emoji._TASKS)

    assert _made(team) == ["a"]
    assert channel.send.await_args.args[0] == (
        "• Copied 1 pinned emoji from Hub: `a`.\n• This server now has 1 emoji.")


async def _perform(report, **kw):
    from contextlib import ExitStack
    from tests.test_server_setup_perform import _invoker, _patched_run, _settings
    from tests.test_server_setup_preflight import _guild as _template_guild
    guild = _template_guild()
    guild.owner_id = 42
    with ExitStack() as st:
        mocks = [st.enter_context(p) for p in _patched_run(AsyncMock(return_value=report))]
        mocks[0].get.return_value = _settings()
        out = await server_setup.perform_setup(
            MagicMock(), MagicMock(), guild, _invoker(), 1000, 70, "Big Hunt", "u", **kw)
    return out, guild


async def test_a_finished_setup_starts_the_copy_and_says_where_the_result_goes():
    channel = MagicMock()
    channel.name = "bot-commands"
    out, guild = await _perform(server_setup.SetupReport(steps=["x"], hunt=MagicMock()),
                                emoji_channel=channel)

    setup_emoji.schedule_copy.assert_called_once()
    args = setup_emoji.schedule_copy.call_args.args
    assert args[1].name == "Hub" and args[2] is guild and args[4] is channel
    assert ("Emoji are being copied from Hub now; the result will be posted in "
            "#bot-commands.") in out.lines


async def test_a_stopped_setup_copies_no_emoji():
    out, _ = await _perform(server_setup.SetupReport(steps=["x"], error="boom"))

    setup_emoji.schedule_copy.assert_not_called()
    assert not any("Emoji" in line for line in out.lines)


# ---------------------------------------------------------------- commands

def _sent(ctx):
    return "\n".join(c.args[0] for c in ctx.send.await_args_list)


def _cog():
    cog = make_cog()
    cog.bot = MagicMock()
    cog.check_is_bot_channel = AsyncMock(return_value=True)
    return cog


async def _command(command, *args, stored=None, fill=40, hub_emoji=("solved", "QD", "what"), **kw):
    cog, ctx = _cog(), make_ctx()
    ctx.guild.emojis = [_emoji(n, i) for i, n in enumerate(hub_emoji)]
    settings = SimpleNamespace(setup_emoji=stored, setup_emoji_fill=fill)
    with patch("bot.cogs.puzzles.GuildSettingsDb") as gdb:
        gdb.get.return_value = settings
        await command.callback(cog, ctx, *args, **kw)
    return ctx, settings, gdb


async def test_set_setup_emoji_saves_the_names_in_the_order_given():
    ctx, settings, gdb = await _command(Puzzles.set_setup_emoji, names="what, QD")
    assert settings.setup_emoji == "what, QD"
    gdb.commit.assert_called_once_with(settings)
    assert "`what`, `QD`" in _sent(ctx)


async def test_set_setup_emoji_refuses_a_typo_and_saves_nothing():
    ctx, settings, gdb = await _command(Puzzles.set_setup_emoji, names="solved, qd, wat",
                                        stored="solved")
    assert settings.setup_emoji == "solved"
    gdb.commit.assert_not_called()
    said = _sent(ctx)
    assert "`qd`, `wat`" in said and "`solved`" not in said
    assert "Nothing was saved" in said


async def test_set_setup_emoji_with_no_argument_clears_the_list():
    ctx, settings, gdb = await _command(Puzzles.set_setup_emoji, stored="solved")
    assert settings.setup_emoji == ""
    gdb.commit.assert_called_once_with(settings)


async def test_set_setup_emoji_fill_saves_a_number():
    ctx, settings, gdb = await _command(Puzzles.set_setup_emoji_fill, "35")
    assert settings.setup_emoji_fill == 35
    gdb.commit.assert_called_once_with(settings)


@pytest.mark.parametrize("bad", ["51", "-1", "ten", "", "4.5"])
async def test_set_setup_emoji_fill_refuses_anything_but_0_to_50(bad):
    ctx, settings, gdb = await _command(Puzzles.set_setup_emoji_fill, bad)
    assert settings.setup_emoji_fill == 40
    gdb.commit.assert_not_called()
    assert "0 to 50" in _sent(ctx)


async def test_show_setup_emoji_marks_a_name_the_hub_no_longer_has():
    ctx, _, _ = await _command(Puzzles.show_setup_emoji, stored="solved, gone, QD", fill=30)
    said = _sent(ctx)
    assert "`solved`, `gone` (**not on this server any more**), `QD`" in said
    assert "up to 30 in all" in said


async def test_show_setup_emoji_shows_the_default_list_for_a_hub_that_never_set_one():
    ctx, _, _ = await _command(Puzzles.show_setup_emoji, hub_emoji=DEFAULT)
    assert ", ".join(f"`{n}`" for n in DEFAULT) in _sent(ctx)
    assert "not on this server" not in _sent(ctx)
    assert "up to 40 in all" in _sent(ctx)


async def _copy_emoji(*, hunt, roster=None, owner=True, admin=False):
    cog, ctx = _cog(), make_ctx()
    ctx.author.id = 42
    ctx.guild.owner_id = 42 if owner else 43
    copy = AsyncMock(return_value=["line one", "line two"])
    with patch("bot.cogs.puzzles.HuntJsonDb") as hdb, \
         patch("bot.cogs.puzzles.GuildSettingsDb") as gdb, \
         patch("bot.cogs.puzzles._holds", return_value=admin), \
         patch("bot.cogs.puzzles.role_panel.find_roster_role", return_value=roster), \
         patch("bot.cogs.puzzles.setup_emoji.copy_from_hub", new=copy):
        hdb.live_team_hunt_for_guild.return_value = hunt
        await Puzzles.copy_emoji.callback(cog, ctx)
    return ctx, copy, gdb, cog


async def test_copy_emoji_explains_on_a_server_with_no_hub():
    ctx, copy, _, _ = await _copy_emoji(hunt=None)
    copy.assert_not_awaited()
    assert "isn't linked to a hub" in _sent(ctx)


async def test_copy_emoji_explains_when_the_hub_cannot_be_found():
    hunt = MagicMock(roster_role_id=70)
    hunt.name = "Big Hunt"
    ctx, copy, _, _ = await _copy_emoji(hunt=hunt, roster=None)
    copy.assert_not_awaited()
    assert "can't find the hub" in _sent(ctx)


async def test_copy_emoji_copies_from_the_hunts_hub_and_reports():
    hunt = MagicMock(roster_role_id=70)
    roster = MagicMock()
    roster.guild.name = "Hub"
    ctx, copy, gdb, cog = await _copy_emoji(hunt=hunt, roster=roster)
    copy.assert_awaited_once_with(cog.bot, roster.guild, ctx.guild, gdb.get.return_value)
    gdb.get.assert_called_once_with(roster.guild.id)
    assert ctx.send.await_args.args[0] == "• line one\n• line two"


async def test_copy_emoji_is_for_the_owner_or_an_admin():
    ctx, copy, _, _ = await _copy_emoji(hunt=MagicMock(), roster=MagicMock(), owner=False)
    copy.assert_not_awaited()
    assert "owner (or an admin here)" in _sent(ctx)

    ctx, copy, _, _ = await _copy_emoji(hunt=MagicMock(), roster=MagicMock(), owner=False,
                                        admin=True)
    copy.assert_awaited_once()
