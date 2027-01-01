"""The four pinned info ("welcome") embeds: dashboard-first titles, the Create
list in the dashboard's group-type order, and Discord's size limits.

render_all() renders all four from the real builders with long, realistic
names and links; test_welcome_message_indentation reuses it."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles import Puzzles
from tests.conftest import make_hunt, make_puzzle, make_round

SITE = "https://puzzbot.example.com"
BOARD = f"{SITE}/hunts/k3x9q2"
LONG = "The Extraordinarily Long-Winded Puzzle About Lighthouses, Keepers and Their Many Cats"


def _cog():
    cog = Puzzles.__new__(Puzzles)
    cog.get_puzzle_sheet = lambda ctx, puzzle, hunt: hunt.google_sheet_id
    cog.service = MagicMock()
    cog.service.get_minis.return_value = []
    return cog


def _guild_data():
    return SimpleNamespace(website_url=SITE)


def _hunt(**kw):
    h = make_hunt(google_sheet_id="1" + "A" * 43, solved_sheet_id="1" + "Z" * 43, **kw)
    h.uid = "k3x9q2"
    h.name = "Brown University Puzzlethon 2026: The Return of the Mystery Hunt Afficionados"
    h.url = "https://puzzlethon.brown.edu/2026/hunt/index.html?team=quarantined-decrypters"
    h.start_timestamp = 1764950400
    h.end_timestamp = 1765123200
    h.username = "quarantined-decrypters-team-login"
    h.password = "correct-horse-battery-staple-extra-long"
    h.team_name = "Q" * 150   # the longest a team name can be
    h.voice_channel_id = 1234567890123456789
    return h


def _group(gtype="Group", target=0):
    g = make_round(id=5, name=LONG, group_code="LH42XY", target_puzzle_id=target)
    g.type = gtype
    return g


def _puzzle(id=88, **kw):
    p = make_puzzle(id=id, name=LONG, status="in progress", puzzle_type="Word", **kw)
    p.url = "https://puzzlethon.brown.edu/2026/puzzles/" + "lighthouse-keepers-cats-" * 4
    p.google_page_id = 987654321
    p.voice_channel_id = 2234567890123456789
    return p


async def hunt_embed(hunt=None):
    channel = MagicMock(); channel.send = AsyncMock()
    await _cog().send_initial_hunt_channel_messages(
        None, channel, hunt=hunt or _hunt(), guild_data=_guild_data())
    return channel.send.await_args.kwargs["embed"]


async def group_embed(gtype="Group", target=0):
    channel = MagicMock(); channel.send = AsyncMock()
    with patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = SimpleNamespace(id=target, channel_mention="<#555000111222333444>")
        await _cog().send_initial_group_channel_messages(
            None, channel, tag_group=_group(gtype, target), hunt=_hunt(), guild_data=_guild_data())
    return channel.send.await_args.kwargs["embed"]


async def meta_embed(gtype="Metapuzzle"):
    channel = MagicMock(); channel.send = AsyncMock()
    await _cog().send_initial_metapuzzle_channel_messages(
        None, channel, tag_group=_group(gtype, 71), hunt=_hunt(),
        puzzle=_puzzle(id=71, is_target=True), guild_data=_guild_data())
    return channel.send.await_args.kwargs["embeds"][0]


async def puzzle_embed(puzzle=None):
    channel = MagicMock(); channel.send = AsyncMock()
    await _cog().send_initial_puzzle_channel_messages(
        None, channel, puzzle=puzzle or _puzzle(), hunt=_hunt(), guild_data=_guild_data())
    return channel.send.await_args.kwargs["embeds"][0]


async def render_all():
    return [
        await hunt_embed(),
        await group_embed(), await group_embed("Metapuzzle", 70),
        await meta_embed("Metapuzzle"), await meta_embed("Capstone"), await meta_embed("Runaround"),
        await puzzle_embed(),
    ]


def _field(embed, name):
    return next(f.value for f in embed.fields if f.name == name)


# ------------------------------------------------------------ Discord limits

def _assert_message_fits(label, embeds):
    """Discord's limits for one message: every embed, every field. An empty
    field value is rejected too (P1: a hunt with no links built one)."""
    assert 1 <= len(embeds) <= 10, label
    for i, embed in enumerate(embeds):
        where = (label, i, embed.title)
        if i == 0:
            assert embed.title, where
        assert len(embed.title or "") <= 256, where
        assert len(embed.description or "") <= 4096, where
        assert len(embed.fields) <= 25, where
        for f in embed.fields:
            assert f.name and len(f.name) <= 256, (where, f.name)
            assert f.value and len(f.value) <= 1024, (where, f.name, len(f.value or ""))
        assert len(embed.footer.text or "") <= 2048, where
    # discord.py's len() counts title, description, fields and footer; the
    # 6000 cap is on the whole message.
    assert sum(len(e) for e in embeds) <= 6000, (label, [len(e) for e in embeds])


def _ten_short_extra_sheets(puzzle):
    # Review P1: ten short names still give a 1,251-character value -- the
    # sheet URLs dominate.
    from bot.store.puzzle_data import AdditionalSheetData
    puzzle.additional_sheets = [
        AdditionalSheetData(google_page_id=str(1_000_000_000 + i), puzzle_name=f"S{i}")
        for i in range(10)]
    return puzzle


def _sixty_answers(puzzle):
    # Review P1: sixty 19-character answers give a 1,199-character Solution.
    from bot.store.answer_data import AnswerData
    texts = [f"ANSWER NUMBER {i:03d}XX" for i in range(60)]
    puzzle.answers = [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]
    puzzle.solution = "/".join(texts)
    puzzle.solved = True
    puzzle.expected_answers = 60
    return puzzle


def _bare_hunt():
    """No sheet, website, voice channel, times or login: nothing for the Hunt
    field's lines, and (with no absolute website_url) no dashboard link."""
    h = make_hunt(google_sheet_id="", solved_sheet_id="")
    h.uid = "k3x9q2"
    h.name = "Bare hunt"
    h.url = ""
    h.start_timestamp = None
    h.end_timestamp = None
    h.username = ""
    h.password = ""
    h.voice_channel_id = None
    return h


def _bare_puzzle(id=88, **kw):
    p = make_puzzle(id=id, name="Bare puzzle", **kw)
    p.url = ""
    p.voice_channel_id = None
    return p


async def _sent(builder, cog=None, **kw):
    channel = MagicMock(); channel.send = AsyncMock()
    await getattr(cog or _cog(), builder)(None, channel, **kw)
    sent = channel.send.await_args.kwargs
    return sent["embeds"] if "embeds" in sent else [sent["embed"]]


async def every_message():
    """(label, embeds) for every pinned-info message shape, ordinary and
    stressed (P1): ten extra sheets, a sixty-answer solution, no links."""
    out = []
    gd, bare_gd = _guild_data(), SimpleNamespace(website_url="")
    out.append(("hunt", await _sent("send_initial_hunt_channel_messages", hunt=_hunt(), guild_data=gd)))
    out.append(("bare hunt", await _sent("send_initial_hunt_channel_messages",
                                         hunt=_bare_hunt(), guild_data=bare_gd)))
    out.append(("hunt with sheets", await _sent(
        "send_initial_hunt_channel_messages",
        cog=_cog_with_hunt_sheets([_hunt_sheet(i, f"{LONG} {i}", 100 + i, thread_id=10**18 + i)
                                   for i in range(12)]),
        hunt=_hunt(), guild_data=gd)))
    for gtype, target in (("Group", 0), ("Metapuzzle", 70)):
        out.append((f"group {gtype}", [await group_embed(gtype, target)]))
    for which in ("meta", "capstone", "puzzle"):
        out.append((f"{which} with add-ons", await addon_embeds(which)))
    for gtype in ("Metapuzzle", "Capstone", "Runaround"):
        for label, puzzle in (
            ("plain", _puzzle(id=71, is_target=True)),
            ("stressed", _sixty_answers(_ten_short_extra_sheets(_puzzle(id=71, is_target=True)))),
        ):
            out.append((f"meta {gtype} {label}", await _sent(
                "send_initial_metapuzzle_channel_messages", tag_group=_group(gtype, 71),
                hunt=_hunt(), puzzle=puzzle, guild_data=gd)))
        out.append((f"bare meta {gtype}", await _sent(
            "send_initial_metapuzzle_channel_messages", tag_group=_group(gtype, 71),
            hunt=_bare_hunt(), puzzle=_bare_puzzle(id=71, is_target=True), guild_data=bare_gd)))
    out.append(("puzzle", await _sent("send_initial_puzzle_channel_messages",
                                      puzzle=_puzzle(), hunt=_hunt(), guild_data=gd)))
    out.append(("stressed puzzle", await _sent(
        "send_initial_puzzle_channel_messages",
        puzzle=_sixty_answers(_ten_short_extra_sheets(_puzzle())), hunt=_hunt(), guild_data=gd)))
    out.append(("bare puzzle", await _sent("send_initial_puzzle_channel_messages",
                                           puzzle=_bare_puzzle(), hunt=_bare_hunt(),
                                           guild_data=bare_gd)))
    return out


async def test_every_welcome_fits_discords_embed_limits():
    for label, embeds in await every_message():
        _assert_message_fits(label, embeds)


async def test_ten_extra_sheets_keep_whole_lines_and_count_the_rest():
    embeds = await _sent("send_initial_puzzle_channel_messages",
                         puzzle=_ten_short_extra_sheets(_puzzle()), hunt=_hunt(),
                         guild_data=_guild_data())
    value = next(f.value for e in embeds for f in e.fields if f.name == "Extra sheets") or ""
    lines = value.splitlines()
    assert lines[0].startswith("1. [S0](")
    kept = [ln for ln in lines if ln[:1].isdigit()]
    assert all(ln.endswith(")") for ln in kept)   # no link cut in half
    assert lines[-1] == f"…and {10 - len(kept)} more — use `!list_sheets`"
    assert 0 < len(kept) < 10


async def test_a_long_solution_is_cut_with_an_ellipsis():
    embeds = await _sent("send_initial_puzzle_channel_messages",
                         puzzle=_sixty_answers(_puzzle()), hunt=_hunt(), guild_data=_guild_data())
    value = _field(embeds[0], "Solution")
    assert len(value) == 1024 and value.endswith("…")
    assert value.startswith("ANSWER NUMBER 000XX/ANSWER NUMBER 001XX/")


async def test_an_empty_links_or_hunt_field_is_left_out():
    hunt = (await _sent("send_initial_hunt_channel_messages", hunt=_bare_hunt(),
                        guild_data=SimpleNamespace(website_url="")))[0]
    assert "Hunt" not in [f.name for f in hunt.fields]
    puzzle = (await _sent("send_initial_puzzle_channel_messages", puzzle=_bare_puzzle(),
                          hunt=_bare_hunt(), guild_data=SimpleNamespace(website_url="")))[0]
    assert "Links" not in [f.name for f in puzzle.fields]


async def test_a_title_longer_than_discord_allows_is_cut_to_256():
    p = _puzzle()
    p.name = "x" * 300
    assert (await puzzle_embed(p)).title == "x" * 256


# ------------------------------------------------------------ dashboard first

async def test_hunt_title_links_the_hunt_dashboard():
    embed = await hunt_embed()
    assert embed.title == _hunt().name
    assert embed.url == BOARD


async def test_group_title_links_the_hunt_dashboard():
    embed = await group_embed()
    assert embed.title == LONG
    assert embed.url == BOARD


@pytest.mark.parametrize("gtype", ["Metapuzzle", "Capstone", "Runaround"])
async def test_meta_title_opens_its_puzzle_on_the_board(gtype):
    embed = await meta_embed(gtype)
    assert embed.title == LONG
    assert embed.url == f"{BOARD}?puzzle=71"


async def test_puzzle_title_opens_its_puzzle_on_the_board():
    embed = await puzzle_embed()
    assert embed.title == LONG
    assert embed.url == f"{BOARD}?puzzle=88"


async def test_a_mini_title_links_the_bare_board():
    # A mini is not on the board's puzzle list, so ?puzzle= would say it's gone.
    assert (await puzzle_embed(_puzzle(id=90, mini_of=88))).url == BOARD


async def test_a_relative_dashboard_url_is_not_set_as_the_title_link():
    # website_url unset -> _overview_url degrades to "/hunts/<uid>"; Discord
    # rejects a relative embed url, which would fail the whole send.
    channel = MagicMock(); channel.send = AsyncMock()
    await _cog().send_initial_hunt_channel_messages(
        None, channel, hunt=_hunt(), guild_data=SimpleNamespace(website_url=""))
    assert channel.send.await_args.kwargs["embed"].url is None


async def test_a_server_with_no_website_url_still_gets_the_dashboard_link(monkeypatch):
    from bot.utils import config
    monkeypatch.setattr(config, "web_frontend_url", SITE)
    embed = (await _sent("send_initial_hunt_channel_messages", hunt=_hunt(),
                         guild_data=SimpleNamespace(website_url="")))[0]
    assert embed.url == BOARD
    assert f"[Dashboard]({BOARD})" in _field(embed, "Hunt")


async def test_dashboard_is_the_first_link_on_every_welcome():
    hunt = await hunt_embed()
    assert _field(hunt, "Hunt").splitlines()[1].startswith(f"[Dashboard]({BOARD}) · ")
    for embed in [await meta_embed(), await puzzle_embed()]:
        assert _field(embed, "Links").startswith(f"[Dashboard]({BOARD})"), embed.title
    for embed in await render_all():
        texts = [embed.description or ""] + [f.name + (f.value or "") for f in embed.fields]
        assert not any("Overview Website" in t for t in texts)


# ------------------------------------------------------------ hunt channel

async def test_create_list_follows_the_dashboard_order_without_r():
    value = _field(await hunt_embed(), "Create (organisers)")
    assert value.splitlines() == [
        "`!mp name` Metapuzzle",
        "`!g name` Group (no meta)",
        "`!cs name` Capstone",
        "`!ra name` Runaround",
    ]
    assert "!r " not in value and "`!r`" not in value


@pytest.mark.parametrize("alias, created", [
    ("mp", "Metapuzzle"), ("g", "Group"), ("cs", "Capstone"), ("ra", "Runaround")])
async def test_each_advertised_alias_creates_what_its_line_says(alias, created):
    from bot.cogs import puzzles as mod
    assert alias in mod.Puzzles.round.aliases
    cog = _cog()
    cog.get_hunt = MagicMock(return_value=_hunt())
    cog.bot = MagicMock()
    cog.service.create_tag_group = AsyncMock(return_value=(MagicMock(), None))
    cog.service.set_source_mode = AsyncMock()
    with patch("bot.core.notifier.DiscordNotifier"):
        await cog._round_impl(MagicMock(), "Bog", alias)
    assert cog.service.create_tag_group.await_args.kwargs["round_type"] == created


async def test_hunt_login_is_omitted_when_unset():
    h = _hunt()
    h.username = h.password = ""
    value = _field(await hunt_embed(h), "Hunt")
    assert "Login" not in value and "Password" not in value


async def test_hunt_login_shows_only_the_parts_that_are_set():
    h = _hunt()
    h.username, h.password = "team", "pw"
    assert _field(await hunt_embed(h), "Hunt").splitlines()[-1] == "Login: team / pw"
    h.password = ""
    assert _field(await hunt_embed(h), "Hunt").splitlines()[-1] == "Login: team"
    h.username, h.password = "", "pw"
    assert _field(await hunt_embed(h), "Hunt").splitlines()[-1] == "Password: pw"


async def test_hunt_team_line_shown_before_login():
    h = _hunt()
    h.team_name = "QD"
    h.username, h.password = "team", "pw"
    assert "Team: QD\nLogin: team / pw" in _field(await hunt_embed(h), "Hunt")


async def test_hunt_team_line_omitted_when_unset():
    h = _hunt()
    h.team_name = None
    assert "Team:" not in _field(await hunt_embed(h), "Hunt")


async def test_hunt_shows_the_voice_channel():
    assert _field(await hunt_embed(), "Hunt").splitlines()[1].endswith(" · 🔊 <#1234567890123456789>")


# ------------------------------------------------------------ meta tagging

async def test_capstone_meta_still_steers_members_to_informs():
    value = _field(await meta_embed("Capstone"), "Tagging (run in the other puzzle's channel)")
    assert value.startswith("`!informs LH42XY` inform this capstone (use this for its members)")
    assert value.index("!informs") < value.index("!feeds_only")
    assert "not for capstones" in value


async def test_plain_meta_tagging_line_leads_with_feeds_only():
    value = _field(await meta_embed("Metapuzzle"), "Tagging (run in the other puzzle's channel)")
    assert value == ("`!feeds_only LH42XY` join this meta and move here · "
                     "`!feeds LH42XY` join, channel stays put · "
                     "`!informs LH42XY` inform it · `!remove_from LH42XY` leave it")


async def test_feeders_is_offered_on_a_meta_only():
    assert "`!feeders N`" in _field(await meta_embed("Metapuzzle"), "Solving")
    assert "!feeders" not in _field(await meta_embed("Capstone"), "Solving")


async def test_meta_keeps_the_sheet_columns_warning():
    assert "first columns of its sheet are the bot's" in (await meta_embed()).description


# ------------------------------------------------------------ style follow-up

async def test_each_kind_has_its_own_colour():
    colours = {
        "hunt": (await hunt_embed()).colour,
        "group": (await group_embed()).colour,
        "meta": (await meta_embed()).colour,
        "puzzle": (await puzzle_embed()).colour,
    }
    colours["capstone"] = (await meta_embed("Capstone")).colour
    colours["runaround"] = (await meta_embed("Runaround")).colour
    assert colours == {
        "hunt": Puzzles.WELCOME_COLOUR_HUNT,
        "group": Puzzles.WELCOME_COLOUR_GROUP,
        "meta": Puzzles.WELCOME_COLOUR_META,
        "capstone": Puzzles.WELCOME_COLOUR_CAPSTONE,
        "runaround": Puzzles.WELCOME_COLOUR_RUNAROUND,
        "puzzle": Puzzles.WELCOME_COLOUR_PUZZLE,
    }
    assert len({c.value for c in colours.values()}) == 6
    # Target kinds match the dashboard badges (MetaBadge.tsx KINDS, Mantine shade 6).
    assert Puzzles.WELCOME_COLOUR_META.value == 0xBE4BDB      # grape.6
    assert Puzzles.WELCOME_COLOUR_CAPSTONE.value == 0xFD7E14  # orange.6
    assert Puzzles.WELCOME_COLOUR_RUNAROUND.value == 0xFA5252  # red.6


async def test_group_chat_has_no_links_field_repeating_the_title():
    for embed in [await group_embed(), await group_embed("Metapuzzle", 70)]:
        assert "Links" not in [f.name for f in embed.fields]
        assert "Dashboard" not in "".join(f.value or "" for f in embed.fields)
        assert embed.url == BOARD


async def test_unset_status_fields_are_omitted_and_set_ones_kept():
    p = _puzzle()
    p.status, p.puzzle_type, p.priority = "", "", None
    names = [f.name for f in (await puzzle_embed(p)).fields]
    assert not {"Status", "Type"} & set(names)
    p.puzzle_type = "Word"
    fields = {f.name: f for f in (await puzzle_embed(p)).fields}
    assert fields["Type"].value == "Word" and fields["Type"].inline
    assert "Status" not in fields
    # A priority nobody set is still shown: it is worked out (bot/core/priority.py).
    assert fields["Priority"].value == "Medium"
    assert not any(f.value == "?" for f in (await puzzle_embed()).fields)


SECTION_ORDER = ["Links", "Solving", "Commands", "Tagging", "Puzzle details", "Organisers"]


def _sections(embed):
    """Non-status field names, with the Tagging heading's suffix dropped."""
    status = {"Status", "Solution", "Answers", "Type", "Priority"}
    return [f.name.split(" (")[0] for f in embed.fields if f.name not in status]


@pytest.mark.parametrize("which", ["meta", "capstone", "puzzle"])
async def test_meta_and_puzzle_share_one_section_order(which):
    embed = await (puzzle_embed() if which == "puzzle"
                   else meta_embed("Capstone" if which == "capstone" else "Metapuzzle"))
    assert _sections(embed) == SECTION_ORDER
    names = [f.name for f in embed.fields]
    # The status row sits between Links and Solving.
    assert names.index("Links") < names.index("Status") < names.index("Solving")


async def test_solve_line_says_the_channel_moves_to_solved():
    for embed in [await meta_embed(), await puzzle_embed()]:
        value = _field(embed, "Solving")
        assert value.startswith("`!s ANSWER` solve it (moves this channel to Solved)")
        assert "archive" not in value


async def test_puzzle_p_line_says_it_adds_alongside_this_puzzle():
    value = _field(await puzzle_embed(), "Commands")
    assert "`!p name` add another puzzle alongside this one" in value
    assert "this round" not in value


@pytest.mark.parametrize("make", ["meta", "runaround", "group", "targeted-group"])
async def test_meta_and_group_footers_carry_the_group_code(make):
    # The capstone's informs-only footer has its own test below.
    embed = await {"meta": lambda: meta_embed(), "runaround": lambda: meta_embed("Runaround"),
                   "group": lambda: group_embed(),
                   "targeted-group": lambda: group_embed("Metapuzzle", 70)}[make]()
    assert embed.footer.text == (
        "Code LH42XY — use it with !feeds / !informs in other puzzles' channels")


async def test_hunt_and_puzzle_embeds_have_no_code_footer():
    for embed in [await hunt_embed(), await puzzle_embed()]:
        assert embed.footer.text is None


# ------------------------------------------------------------ add-on embeds

def _with_addons(puzzle):
    """Give ``puzzle`` two extra sheets; the cog returned serves two minis and
    two pinned images, so the pin carries all three add-on embeds."""
    from bot.core.pin_images import PinImage
    from bot.store.puzzle_data import AdditionalSheetData
    puzzle.additional_sheets = [
        AdditionalSheetData(google_page_id="11", puzzle_name="Grid scratch"),
        AdditionalSheetData(google_page_id="12", puzzle_name="Cat census"),
    ]
    minis = []
    for i, solved in ((1, True), (2, False)):
        m = make_puzzle(id=200 + i, name=f"Keeper {i}", mini_of=puzzle.id, solved=solved,
                        solution="LAMP" if solved else None)
        m.channel_id = 300 + i
        m.google_page_id = str(400 + i)
        minis.append(m)
    images = [PinImage(31, "the cat map", True), PinImage(32, None, False)]
    return minis, images


async def addon_embeds(which):
    gtype = {"meta": "Metapuzzle", "capstone": "Capstone"}.get(which)
    puzzle = _puzzle(id=71 if gtype else 88, is_target=bool(gtype))
    minis, images = _with_addons(puzzle)
    cog = _cog()
    cog.service.get_minis.return_value = minis
    channel = MagicMock(); channel.send = AsyncMock()
    with patch("bot.cogs.puzzles.pin_images_for", return_value=images):
        if gtype:
            await cog.send_initial_metapuzzle_channel_messages(
                None, channel, tag_group=_group(gtype, 71), hunt=_hunt(), puzzle=puzzle,
                guild_data=_guild_data())
        else:
            await cog.send_initial_puzzle_channel_messages(
                None, channel, puzzle=puzzle, hunt=_hunt(), guild_data=_guild_data())
    return channel.send.await_args.kwargs["embeds"]


@pytest.mark.parametrize("which, colour", [
    ("meta", Puzzles.WELCOME_COLOUR_META), ("capstone", Puzzles.WELCOME_COLOUR_CAPSTONE),
    ("puzzle", Puzzles.WELCOME_COLOUR_PUZZLE)])
async def test_add_on_embeds_take_the_main_embeds_colour(which, colour):
    embeds = await addon_embeds(which)
    assert len(embeds) == 4   # main, extra sheets, images, minis
    assert [e.colour for e in embeds] == [colour] * 4


async def test_add_on_headings_match_the_main_embeds_style():
    main, sheets, images, minis = await addon_embeds("meta")
    assert [f.name for f in sheets.fields] == ["Extra sheets"]
    assert [f.name for f in images.fields] == ["Images"]
    assert minis.title == "Mini-puzzles"
    assert (sheets.fields[0].value or "").splitlines()[0].startswith("1. [Grid scratch](")
    assert sum(len(e) for e in [main, sheets, images, minis]) <= 6000


@pytest.mark.parametrize("with_images", [False, True])
async def test_a_full_pin_with_many_extra_sheets_and_minis_stays_under_6000(with_images):
    """Review repro: 5 extra sheets + 40 long-named minis built [1756, 557, 5886]
    = 8199 chars, because the minis embed only reserved its own title, and
    Discord rejected the whole pin edit (50035). It now spends only what the
    rest of the message leaves, and says how many it dropped."""
    from bot.core.pin_images import PinImage
    from bot.store.puzzle_data import AdditionalSheetData
    puzzle = _puzzle(id=88)
    puzzle.additional_sheets = [
        AdditionalSheetData(google_page_id=str(1000 + i),
                            puzzle_name=f"Extra working sheet number {i} for the long grid")
        for i in range(5)]
    minis = []
    for i in range(40):
        m = make_puzzle(id=500 + i, mini_of=88,
                        name=f"Mini puzzle {i} with a fairly long descriptive name attached")
        m.channel_id = 1300000000000000000 + i
        m.google_page_id = str(600000 + i)
        minis.append(m)
    images = [PinImage(700 + i, f"evidence note {i}", i % 2 == 0) for i in range(12)] if with_images else []
    cog = _cog()
    cog.service.get_minis.return_value = minis
    channel = MagicMock(); channel.send = AsyncMock()
    with patch("bot.cogs.puzzles.pin_images_for", return_value=images):
        await cog.send_initial_puzzle_channel_messages(
            None, channel, puzzle=puzzle, hunt=_hunt(), guild_data=_guild_data())
    embeds = channel.send.await_args.kwargs["embeds"]
    assert sum(len(e) for e in embeds) <= 6000, [len(e) for e in embeds]
    mini_embed = embeds[-1]
    assert mini_embed.title == "Mini-puzzles"
    more = next(f.value for f in mini_embed.fields if f.name == "More")
    assert more.startswith("…and ") and more.endswith("more — use `!list_minis`")
    if with_images:
        assert any(f.name == "Images" for e in embeds for f in e.fields)


async def test_dashboard_link_is_left_out_without_an_absolute_base():
    cog = _cog()
    channel = MagicMock(); channel.send = AsyncMock()
    gd = SimpleNamespace(website_url="")
    await cog.send_initial_hunt_channel_messages(None, channel, hunt=_hunt(), guild_data=gd)
    hunt = channel.send.await_args.kwargs["embed"]
    assert "Dashboard" not in _field(hunt, "Hunt")
    assert _field(hunt, "Hunt").splitlines()[1].startswith("[Hunt website](")
    await cog.send_initial_puzzle_channel_messages(None, channel, puzzle=_puzzle(), hunt=_hunt(),
                                                   guild_data=gd)
    links = _field(channel.send.await_args.kwargs["embeds"][0], "Links")
    assert "Dashboard" not in links and links.startswith("[Puzzle](")


async def test_capstone_footer_says_informs_only():
    assert (await meta_embed("Capstone")).footer.text == (
        "Code LH42XY — use it with !informs in other puzzles' channels")
    assert "!feeds" in (await meta_embed("Runaround")).footer.text


async def test_a_mini_threads_solve_line_says_it_archives_the_thread():
    mini = await puzzle_embed(_puzzle(id=90, mini_of=88))
    assert _field(mini, "Solving").startswith("`!s ANSWER` solve it (archives this thread)")
    assert "(moves this channel to Solved)" in _field(await puzzle_embed(), "Solving")


async def test_a_minis_pin_offers_several_answers_and_says_p_asks_which():
    mini = await puzzle_embed(_puzzle(id=90, mini_of=88))
    solving = _field(mini, "Solving")
    assert "`!answers N` how many" in solving and "`!ps ANSWER` add one of several answers" in solving
    assert _field(mini, "Commands") == (
        "`!info` re-post this \u00b7 `!p name` add a mini or a puzzle (it asks which)")


async def test_an_ordinary_puzzles_pin_is_unchanged_by_minis_taking_answers():
    embed = await puzzle_embed()
    assert [(f.name, f.value) for f in embed.fields if f.name != "Links"] == [
        ("Status", "In Progress"), ("Type", "Word"), ("Priority", "Medium"),
        ("Solving",
         "`!s ANSWER` solve it (moves this channel to Solved) \u00b7 `!mark_as_complete` solved, no answer\n"
         "`!ps ANSWER` add one of several answers \u00b7 `!answers N` how many (`N?` a guess; "
         "solves once all are in) \u00b7 `!remove_answer ANSWER` take one back \u00b7 `!unsolve` reopen"),
        ("Commands", "`!info` re-post this \u00b7 `!p name` add another puzzle alongside this one"),
        ("Tagging (CODE is in the group's pinned message)",
         "`!feeds CODE` feed a meta \u00b7 `!informs CODE` inform a meta or capstone \u00b7 "
         "`!remove_from CODE` leave it"),
        ("Puzzle details",
         "`!status S` \u00b7 `!type T` \u00b7 `!priority P` \u00b7 `!link url` set this puzzle's details\n"
         "`!note text` add a note \u00b7 `!notes` list them \u00b7 `!erase_note N` erase one\n"
         "`!clue text` log a clue to the evidence sheet (`!clues` for several) \u00b7 "
         "`!add_sheet name` add a working sheet"),
        ("Organisers",
         "`!rename_puzzle name` rename this puzzle \u00b7 `!make_target` make it its group's meta, "
         "capstone or runaround"),
    ]


@pytest.mark.asyncio
async def test_hunt_and_puzzle_pins_have_no_description_line():
    """User, 2026-11-29: the one-line preamble under the title goes on the hunt
    and puzzle pins (metas keep theirs: it warns the sheet's first columns are
    the bot's; group chats keep theirs: it names the target)."""
    assert not (await hunt_embed()).description
    assert not (await puzzle_embed()).description


# ------------------------------------------------------------ !list_sheets

def _extra_sheets(puzzle, n):
    from bot.store.puzzle_data import AdditionalSheetData
    puzzle.additional_sheets = [
        AdditionalSheetData(google_page_id=str(1_000_000_000 + i), puzzle_name=f"Sheet {i}")
        for i in range(n)]
    return puzzle


async def _list_sheets(puzzle):
    cog = _cog()
    hunt = _hunt()
    cog.get_puzzle = lambda ctx: puzzle
    cog.get_hunt = lambda ctx: hunt
    cog.get_additional_sheet_spreadsheet = lambda ctx, sheet, hunt=None: "1" + "A" * 43
    ctx = MagicMock()
    ctx.send = AsyncMock()
    await Puzzles.list_additional_sheets.callback(cog, ctx)
    return ctx.send.await_args.kwargs["embed"]


def _listed(embed):
    text = "\n".join([embed.description or ""] + [f.value for f in embed.fields])
    return [ln for ln in text.splitlines() if ln[:1].isdigit()]


async def test_list_sheets_lists_every_sheet_past_one_fields_limit():
    """Ten sheets already pass a field's 1,024 characters; !list_sheets is
    where the pin's capped list points, so it must show all of them."""
    embed = await _list_sheets(_extra_sheets(_puzzle(), 10))
    _assert_message_fits("list_sheets x10", [embed])
    listed = _listed(embed)
    assert [ln.split(".")[0] for ln in listed] == [str(i) for i in range(1, 11)]
    assert all(ln.endswith(")") for ln in listed)   # no link cut in half


async def test_list_sheets_counts_what_cannot_fit_one_message():
    embed = await _list_sheets(_extra_sheets(_puzzle(), 80))
    _assert_message_fits("list_sheets x80", [embed])
    listed = _listed(embed)
    assert all(ln.endswith(")") for ln in listed)
    assert 10 < len(listed) < 80
    assert embed.fields[-1].value == f"…and {80 - len(listed)} more."


def _hunt_sheet(id, name, page_id, thread_id=None):
    from bot.store.puzzle_data import AdditionalSheetData
    return AdditionalSheetData(id=id, hunt_id=10, puzzle_name=name,
                               google_page_id=page_id, thread_id=thread_id)


def _cog_with_hunt_sheets(sheets):
    cog = _cog()
    cog.service.get_hunt_sheets.return_value = sheets
    return cog


async def test_hunt_pin_lists_working_sheets_with_threads():
    """Two sheets, ids out of order, so the numbering must come from the list
    order (as !list_sheets numbers them), not from the ids."""
    cog = _cog_with_hunt_sheets([_hunt_sheet(7, "alt text", 111, thread_id=9001),
                                 _hunt_sheet(2, "loose grid", 222)])
    embeds = await _sent("send_initial_hunt_channel_messages", cog=cog,
                         hunt=_hunt(), guild_data=_guild_data())
    assert len(embeds) == 2
    assert embeds[1].fields[0].name == "Working sheets"
    lines = embeds[1].fields[0].value.splitlines()
    assert lines[0].startswith("1: [alt text](") and "<#9001>" in lines[0]
    assert lines[1].startswith("2: [loose grid](") and "<#" not in lines[1]
    assert embeds[1].colour == embeds[0].colour


async def test_hunt_pin_without_sheets_is_one_embed():
    embeds = await _sent("send_initial_hunt_channel_messages",
                         cog=_cog_with_hunt_sheets([]), hunt=_hunt(), guild_data=_guild_data())
    assert len(embeds) == 1
    assert "Working sheets" not in [f.name for f in embeds[0].fields]


async def test_a_mini_is_not_offered_tagging_or_make_target():
    # A mini refuses !feeds / !informs / !remove_from and !make_target, so its
    # info must not advertise them (seen on the test site, 2026-12-12).
    mini = await puzzle_embed(_puzzle(id=90, mini_of=88))
    assert not any(f.name.startswith("Tagging") for f in mini.fields)
    assert "!make_target" not in _field(mini, "Organisers")
    assert "`!rename_puzzle name` rename this puzzle" in _field(mini, "Organisers")
    ordinary = await puzzle_embed()
    assert any(f.name.startswith("Tagging") for f in ordinary.fields)
    assert "`!make_target`" in _field(ordinary, "Organisers")


# A group with a spreadsheet of its own links it (hand-test 2026-12-25, D25): an
# empty group is not on the board, so its welcome is the only way to its file.

async def test_a_group_with_a_spreadsheet_links_it_and_one_without_has_no_links_field():
    async def embed_for(sheet_id):
        channel = MagicMock(); channel.send = AsyncMock()
        group = _group()
        group.google_sheet_id = sheet_id
        with patch("bot.cogs.puzzles.PuzzleJsonDb"):
            await _cog().send_initial_group_channel_messages(
                None, channel, tag_group=group, hunt=_hunt(), guild_data=_guild_data())
        return channel.send.await_args.kwargs["embed"]

    with_file = {f.name: f.value for f in (await embed_for("GROUPFILE1")).fields}
    assert with_file["Links"] == (
        "[Group spreadsheet](https://docs.google.com/spreadsheets/d/GROUPFILE1)")
    assert "Links" not in {f.name for f in (await embed_for("")).fields}


async def test_a_groups_welcome_links_its_page_before_its_spreadsheet():
    channel = MagicMock(); channel.send = AsyncMock()
    group = _group()
    group.url, group.google_sheet_id = "https://a.ex/plum", "GROUPFILE1"
    with patch("bot.cogs.puzzles.PuzzleJsonDb"):
        await _cog().send_initial_group_channel_messages(
            None, channel, tag_group=group, hunt=_hunt(), guild_data=_guild_data())
    assert _field(channel.send.await_args.kwargs["embed"], "Links") == (
        "[Group page](https://a.ex/plum) · "
        "[Group spreadsheet](https://docs.google.com/spreadsheets/d/GROUPFILE1)")


# Every group with its own category now has a chat (user, 2026-12-31), so this
# welcome is also read by groups that already have a target.

async def test_the_chat_of_a_group_with_a_target_does_not_offer_to_make_one():
    for gtype in ("Metapuzzle", "Capstone", "Runaround"):
        targeted = await group_embed(gtype, 70)
        assert "<#555000111222333444>" in targeted.description
        assert "!make_target" not in _field(targeted, "Organisers")
        assert "`!sync`" in _field(targeted, "Organisers")
    plain = await group_embed("Group", 0)
    assert "`!make_target`" in _field(plain, "Organisers")


async def test_the_chat_of_a_capstone_recommends_informs():
    capstone = await group_embed("Capstone", 70)
    tagging = _field(capstone, "Tagging (run in the other puzzle's channel)")
    assert tagging.startswith("`!informs LH42XY` inform this capstone")
    assert "!informs" in capstone.footer.text and "!feeds" not in capstone.footer.text
    meta = await group_embed("Metapuzzle", 70)
    assert _field(meta, "Tagging (run in the other puzzle's channel)").startswith(
        "`!feeds_only LH42XY` join this group")
