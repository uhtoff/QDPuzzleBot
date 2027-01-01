"""bot/core/group_chat.py: a group's general chat is found by its stored channel
id. The old name rules survive only in find_existing, for adoption."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.core import category_layout, group_chat
from bot.core.discord_channels import SOLVE_DIVIDER
from tests.conftest import make_hunt, make_round

CAT, OTHER_CAT = 100, 200


def _chan(id, name, category=None):
    ch = MagicMock()
    ch.id = id
    ch.name = name
    if category is not None:
        ch.category = category
        ch.category_id = category.id
        category.text_channels.append(ch)
    return ch


def _category(cid=CAT):
    return SimpleNamespace(id=cid, text_channels=[])


def _guild(*categories, loose=()):
    guild = MagicMock()
    guild.categories = list(categories)
    by_id = {c.id: c for c in loose}
    for category in categories:
        by_id.update({c.id: c for c in category.text_channels})
    guild.get_channel.side_effect = by_id.get
    return guild


def _group(name="Plum", category_id=CAT, target=0, gid=5, stored=0):
    group = make_round(id=gid, name=name, category_id=category_id,
                       target_puzzle_id=target)
    group.type = "Metapuzzle" if target else "Group"
    group.chat_channel_id = stored
    return group


@pytest.fixture
def db():
    """The three tables find_existing consults, empty unless a test fills them:
    puzzle channel ids, stored chats {channel id: group}, group homes
    {channel id: group} and hunt general channel ids."""
    state = SimpleNamespace(puzzles=set(), chats={}, homes={}, hunts=set())
    with patch("bot.core.group_chat.PuzzleJsonDb") as pdb, \
         patch("bot.core.group_chat.TagGroupJsonDb") as tdb, \
         patch("bot.core.group_chat.HuntJsonDb") as hdb:
        pdb.get_solved_by_channel_ids.side_effect = lambda ids: {
            cid: False for cid in ids if cid in state.puzzles}
        tdb.get_by_chat_channel.side_effect = state.chats.get
        tdb.get_by_attr.side_effect = lambda **kw: state.homes.get(kw.get("category_id"))
        hdb.get_by_attr.side_effect = lambda **kw: (
            object() if kw.get("channel_id") in state.hunts else None)
        state.tdb = tdb
        yield state


# ------------------------------------------------------------ name

def test_chat_name():
    assert group_chat.chat_name("Plum") == "plum-general"
    assert group_chat.chat_name("The Plum!") == "the-plum-general"


def test_chat_name_fits_discords_limit_and_keeps_the_suffix():
    name = group_chat.chat_name("a" * 100)
    assert len(name) <= 100
    assert name.endswith("-general")


# ------------------------------------------------------------ channel

def test_channel_is_the_stored_one_whatever_its_name():
    cat = _category()
    stored = _chan(300, "anything", cat)
    _chan(301, "plum", cat)
    assert group_chat.channel(_guild(cat), _group(stored=300)) is stored


def test_channel_is_none_when_the_stored_channel_has_gone():
    cat = _category()
    _chan(301, "plum", cat)
    assert group_chat.channel(_guild(cat), _group(stored=300)) is None


def test_channel_is_none_when_nothing_is_stored():
    cat = _category()
    _chan(301, "plum", cat)
    assert group_chat.channel(_guild(cat), _group()) is None


# ------------------------------------------------------------ make

def _making_guild(category):
    guild = MagicMock()

    async def create(name, **kwargs):
        return _chan(900, name, category)
    guild.create_text_channel = AsyncMock(side_effect=create)
    return guild


async def test_make_creates_a_channel_in_the_category_and_stores_it():
    cat = _category()
    guild = _making_guild(cat)
    group = _group()
    with patch("bot.core.group_chat.TagGroupJsonDb") as tdb:
        made = await group_chat.make(guild, group, cat)
    # No overwrites: the channel takes the category's, so it is gated as that is.
    guild.create_text_channel.assert_awaited_once_with("plum-general", category=cat)
    tdb.set_chat_channel.assert_called_once_with(5, 900)
    assert made.id == 900
    assert group.chat_channel_id == 900


async def test_make_never_reuses_a_channel_of_the_same_name():
    cat = _category()
    _chan(300, "plum-general", cat)
    guild = _making_guild(cat)
    with patch("bot.core.group_chat.TagGroupJsonDb"):
        made = await group_chat.make(guild, _group(), cat, position=7)
    guild.create_text_channel.assert_awaited_once_with(
        "plum-general-1", category=cat, position=7)
    assert made.id == 900


@pytest.mark.parametrize("delete_fails", [False, True])
async def test_make_leaves_no_channel_when_it_cannot_be_recorded(delete_fails):
    cat = _category()
    made = MagicMock(id=900)
    made.delete = AsyncMock(side_effect=OSError("gone") if delete_fails else None)
    guild = MagicMock()
    guild.create_text_channel = AsyncMock(return_value=made)
    group = _group()
    with patch("bot.core.group_chat.TagGroupJsonDb") as tdb:
        tdb.set_chat_channel.side_effect = RuntimeError("db down")
        # The database error, even when the delete fails too.
        with pytest.raises(RuntimeError, match="db down"):
            await group_chat.make(guild, group, cat)
    made.delete.assert_awaited_once()
    assert group.chat_channel_id == 0


# ------------------------------------------------------------ find_existing

def test_find_existing_by_name_in_the_groups_category(db):
    cat = _category()
    _chan(301, "feeder", cat)
    chat = _chan(300, "plum", cat)
    assert group_chat.find_existing(_guild(cat), _group(target=7)) is chat


def test_find_existing_in_the_category_a_folded_group_sits_in(db):
    other = _category(OTHER_CAT)
    target_ch = _chan(400, "⭐🧩-plum", other)
    chat = _chan(300, "plum", other)
    db.puzzles.add(400)
    # A folded group's home is its target's channel.
    group = _group(category_id=400, target=7)
    assert group_chat.find_existing(_guild(other), group) is chat
    assert target_ch is not chat


def test_find_existing_a_plain_groups_single_channel_home(db):
    cat = _category(OTHER_CAT)
    home = _chan(300, "renamed-by-hand", cat)
    group = _group(category_id=300)
    assert group_chat.find_existing(_guild(cat), group) is home


def test_find_existing_a_targeted_groups_channel_home_is_not_its_chat(db):
    cat = _category(OTHER_CAT)
    _chan(300, "something", cat)
    group = _group(category_id=300, target=7)
    assert group_chat.find_existing(_guild(cat), group) is None


def test_find_existing_a_plain_groups_only_unowned_channel(db):
    cat = _category()
    _chan(400, "feeder", cat)
    chat = _chan(300, "renamed-by-hand", cat)
    db.puzzles.add(400)
    assert group_chat.find_existing(_guild(cat), _group()) is chat


def test_find_existing_a_targeted_groups_unowned_channel_is_left(db):
    cat = _category()
    _chan(300, "renamed-by-hand", cat)
    assert group_chat.find_existing(_guild(cat), _group(target=7)) is None


def test_find_existing_two_unowned_channels_is_neither(db):
    cat = _category()
    _chan(300, "one", cat)
    _chan(301, "two", cat)
    assert group_chat.find_existing(_guild(cat), _group()) is None


def test_find_existing_never_the_divider(db):
    cat = _category()
    _chan(300, SOLVE_DIVIDER, cat)
    assert group_chat.find_existing(_guild(cat), _group()) is None


@pytest.mark.parametrize("name", ["plum", "plum-general", "anything"])
def test_find_existing_never_a_puzzles_channel(db, name):
    cat = _category()
    _chan(400, name, cat)
    db.puzzles.add(400)
    assert group_chat.find_existing(_guild(cat), _group()) is None


def test_find_existing_never_a_puzzles_channel_as_a_channel_home(db):
    cat = _category(OTHER_CAT)
    _chan(400, "plum", cat)
    db.puzzles.add(400)
    assert group_chat.find_existing(_guild(cat), _group(category_id=400)) is None


@pytest.mark.parametrize("owner", ["chats", "homes", "hunts"])
def test_find_existing_never_a_channel_something_else_owns(db, owner):
    cat = _category()
    _chan(300, "plum", cat)
    if owner == "hunts":
        db.hunts.add(300)
    else:
        getattr(db, owner)[300] = _group(gid=6)
    assert group_chat.find_existing(_guild(cat), _group()) is None


def test_find_existing_none_without_a_home(db):
    group = _group(category_id=0)
    guild = _guild()
    assert group_chat.find_existing(guild, group) is None


# ------------------------------------------------------------ rename

def test_rename_plan_renames_a_folded_chat_where_it_sits():
    other = _category(OTHER_CAT)
    chat = _chan(300, "plum-general", other)
    dao = MagicMock()
    dao.get_for_group.return_value = []
    group = _group(category_id=400, target=7, stored=300)
    plan = category_layout.group_rename_plan(_guild(other), group, "Pear", dao)
    assert plan == [(chat, "pear-general")]   # not the category it sits in


def test_rename_plan_takes_the_next_free_name_on_a_clash():
    cat = _category()
    chat = _chan(300, "plum-general", cat)
    _chan(400, "pear-general", cat)
    dao = MagicMock()
    dao.get_for_group.return_value = []
    plan = category_layout.group_rename_plan(
        _guild(cat), _group(target=7, stored=300), "Pear", dao)
    assert (chat, "pear-general-1") in plan


@pytest.mark.parametrize("current", ["pear-general-1", "pear-general-3"])
def test_rename_plan_leaves_a_chat_that_already_has_its_numbered_name(current):
    cat = _category()
    chat = _chan(300, current, cat)
    _chan(400, "pear-general", cat)
    dao = MagicMock()
    dao.get_for_group.return_value = []
    plan = category_layout.group_rename_plan(
        _guild(cat), _group("Pear", target=7, stored=300), "Pear!", dao)
    assert [obj for obj, _ in plan if obj is chat] == []


def test_rename_plan_drops_the_number_once_the_plain_name_is_free():
    cat = _category()
    chat = _chan(300, "pear-general-1", cat)
    dao = MagicMock()
    dao.get_for_group.return_value = []
    plan = category_layout.group_rename_plan(
        _guild(cat), _group("Pear", target=7, stored=300), "Pear!", dao)
    assert (chat, "pear-general") in plan


def test_name_for_keeps_a_numbered_name_trimmed_to_discords_limit():
    cat = _category()
    want = group_chat.chat_name("a" * 100)
    chat = _chan(300, want[:98] + "-1", cat)
    _chan(400, want, cat)
    assert group_chat.name_for(chat, "a" * 100) == chat.name


# ------------------------------------------------------------ adopt

def test_adopt_stores_what_it_finds_and_reports_plain_groups_without(db):
    plum, pear, fig, lime = (_category(c) for c in (100, 200, 300, 400))
    _chan(1001, "plum", plum)
    _chan(2001, "one", pear)
    _chan(2002, "two", pear)
    kept = _chan(3001, "fig", fig)
    guild = _guild(plum, pear, fig, lime)
    groups = [_group("Plum", 100, gid=1),
              _group("Pear", 200, gid=2),             # two unowned: none found
              _group("Fig", 300, gid=3, stored=999),  # stored (and gone): left alone
              _group("Lime", 400, target=7, gid=4)]   # targeted: not reported
    db.tdb.get_all.return_value = groups

    missing = group_chat.adopt(guild, make_hunt(id=1))

    db.tdb.set_chat_channel.assert_called_once_with(1, 1001)
    assert [g.chat_channel_id for g in groups] == [1001, 0, 999, 0]
    assert missing == [groups[1]]
    # Nothing made, renamed or deleted.
    guild.create_text_channel.assert_not_called()
    for ch in [kept, *plum.text_channels, *pear.text_channels]:
        ch.edit.assert_not_called()
        ch.delete.assert_not_called()


async def test_on_ready_adopts_every_hunt_and_one_failure_stops_nothing():
    from bot.cogs.settings import Settings
    bot = MagicMock()
    guild = MagicMock(id=777)
    bot.guilds = [guild]
    cog = Settings(bot)
    hunts = [make_hunt(id=1), make_hunt(id=2)]
    seen = []

    def adopt(g, hunt, recorded):
        seen.append((g, hunt.id))
        if hunt.id == 1:
            raise RuntimeError("boom")
        return []

    with patch.object(Settings, "_ensure_guild_settings"), \
         patch("bot.cogs.settings.HuntJsonDb") as hdb, \
         patch("bot.cogs.settings.group_chat.adopt", side_effect=adopt):
        hdb.get_all_for_guild.return_value = hunts
        await cog.on_ready()
        await cog.on_ready()   # a reconnect: not again
        await asyncio.wait_for(cog._adopt_task, timeout=5)

    hdb.get_all_for_guild.assert_called_once_with(777)
    assert seen == [(guild, 1), (guild, 2)]


def _adopted_line(caplog):
    return [r.getMessage() for r in caplog.records
            if r.name == "bot.cogs.settings" and r.levelname == "INFO"]


async def test_start_up_logs_how_many_chats_it_recorded(db, caplog):
    """Counted as they are recorded, so a hunt that fails half-way counts for
    those it did."""
    from bot.cogs.settings import Settings
    caplog.set_level("INFO")
    homes = [_category(100 * i) for i in range(1, 7)]
    for i, home in enumerate(homes, 1):
        _chan(1000 * i, f"g{i}", home)
    guild = _guild(*homes)
    guild.id = 777
    groups = {1: [_group("G1", 100, gid=1), _group("G2", 200, gid=2)],
              2: [_group("G3", 300, gid=3, stored=999)],          # nothing to record
              3: [_group("G4", 400, gid=4), _group("G5", 500, gid=5)]}
    db.tdb.get_all.side_effect = groups.__getitem__
    db.tdb.set_chat_channel.side_effect = (
        lambda gid, cid: (_ for _ in ()).throw(RuntimeError("gone")) if gid == 5 else None)
    with patch("bot.cogs.settings.HuntJsonDb") as hdb:
        hdb.get_all_for_guild.return_value = [make_hunt(id=i) for i in groups]
        await Settings(MagicMock(guilds=[guild]))._adopt_group_chats()
    assert _adopted_line(caplog) == [
        "group chats at start-up: recorded 3 in 2 hunts, 1 hunt failed"]


@pytest.mark.parametrize("listed, line", [
    (True, "group chats at start-up: recorded 0 in 0 hunts, 0 hunts failed"),
    (False, "group chats at start-up: recorded 0 in 0 hunts, 0 hunts failed, "
            "and the hunts of 1 server could not be listed")])
async def test_start_up_logs_the_line_when_nothing_was_recorded(caplog, listed, line):
    from bot.cogs.settings import Settings
    caplog.set_level("INFO")
    with patch("bot.cogs.settings.HuntJsonDb") as hdb, \
            patch("bot.cogs.settings.group_chat.adopt", return_value=[]):
        hdb.get_all_for_guild.side_effect = (
            None if listed else RuntimeError("gone"))
        hdb.get_all_for_guild.return_value = [make_hunt(id=1)]
        await Settings(MagicMock(guilds=[MagicMock(id=777)]))._adopt_group_chats()
    assert _adopted_line(caplog) == [line]


# ------------------------------------------------------------ has_posts

BOT = 1


def _history(*author_ids, error=None):
    async def history(limit=None):
        for i, author_id in enumerate(author_ids):
            yield SimpleNamespace(id=900 + i, author=SimpleNamespace(id=author_id))
        if error is not None:
            raise error
    return SimpleNamespace(id=300, history=history)


async def test_has_posts_only_this_bot_is_false():
    assert await group_chat.has_posts(_history(BOT, BOT), BOT) is False


async def test_has_posts_one_person():
    assert await group_chat.has_posts(_history(BOT, 42, BOT), BOT) is True


async def test_has_posts_can_leave_out_the_message_that_asks():
    assert await group_chat.has_posts(_history(BOT, 42), BOT, ignore_message_id=901) is False
    assert await group_chat.has_posts(_history(42, 42), BOT, ignore_message_id=901) is True


async def test_has_posts_a_relay_webhook_counts():
    # A message sent from the extension: the author is the webhook, not us.
    assert await group_chat.has_posts(_history(555000), BOT) is True


async def test_has_posts_unreadable_history_counts_as_posted():
    error = discord.Forbidden(MagicMock(status=403, reason="no"), "no access")
    assert await group_chat.has_posts(_history(BOT, error=error), BOT) is True


@pytest.mark.parametrize("error", [
    OSError("connection dropped"), asyncio.TimeoutError(),
    discord.RateLimited(30.0)], ids=["os", "timeout", "rate-limited"])
async def test_has_posts_any_failure_to_read_counts_as_posted(error):
    assert await group_chat.has_posts(_history(BOT, error=error), BOT) is True


async def test_has_posts_lets_cancellation_through():
    with pytest.raises(asyncio.CancelledError):
        await group_chat.has_posts(_history(BOT, error=asyncio.CancelledError()), BOT)
