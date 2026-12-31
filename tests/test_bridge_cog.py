"""Bridge cog: kind tagging, puzzle-channel gate, and worker DB ops."""
import asyncio
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _make_cog():
    from bot.cogs.bridge import MessageBridge
    bot = MagicMock()
    bot.application_id = 999
    cog = MessageBridge(bot)
    cog._puzzle_channels = {100}   # only channel 100 is a tracked puzzle channel
    cog._worker = MagicMock()      # simulate the running/enabled state
    return cog


def _msg(*, mid, cid, author_id, is_bot, content, guild_id=42):
    m = MagicMock()
    m.id = mid
    m.channel = MagicMock(); m.channel.id = cid
    m.guild = MagicMock(); m.guild.id = guild_id
    m.webhook_id = None
    m.author = MagicMock(); m.author.id = author_id; m.author.bot = is_bot
    m.author.display_name = "Ann"
    m.author.display_avatar = MagicMock(); m.author.display_avatar.url = "http://a/av.png"
    m.content = content
    m.created_at = MagicMock()
    m.created_at.replace.return_value = "2026-07-06 00:00:00"
    m.reference = None
    m.attachments = []
    m.embeds = []
    return m


def test_kind_human_bot_command():
    from bot.cogs.bridge import KIND_HUMAN, KIND_THIS_BOT, KIND_OTHER_BOT, KIND_COMMAND
    cog = _make_cog()
    assert cog._kind_for(_msg(mid=1, cid=100, author_id=1, is_bot=False, content="hi")) == KIND_HUMAN
    assert cog._kind_for(_msg(mid=1, cid=100, author_id=1, is_bot=False, content="!s ANSWER")) == KIND_COMMAND
    assert cog._kind_for(_msg(mid=1, cid=100, author_id=999, is_bot=True, content="x")) == KIND_THIS_BOT
    assert cog._kind_for(_msg(mid=1, cid=100, author_id=5, is_bot=True, content="x")) == KIND_OTHER_BOT


async def test_on_message_gate_drops_non_puzzle_channel():
    cog = _make_cog()
    # 777 is unknown -> lazy DB lookup says "not a puzzle channel"; dropped + negative-cached.
    # (The hunt lookup is new: an unknown channel is also checked against hunts.)
    with patch.object(cog, "_lookup_puzzle_channel", return_value=False) as look, \
         patch.object(cog, "_lookup_hunt_channel", return_value=False) as hunt_look, \
         patch.object(cog, "_lookup_group_channel", return_value=False) as group_look:
        await cog.on_message(_msg(mid=1, cid=777, author_id=1, is_bot=False, content="hi"))
        # A second message is served from the negative cache: no further lookups.
        await cog.on_message(_msg(mid=2, cid=777, author_id=1, is_bot=False, content="again"))
    assert cog._queue.empty()
    look.assert_called_once_with(777)
    hunt_look.assert_called_once_with(777)
    group_look.assert_called_once_with(777)
    assert 777 in cog._non_puzzle_channels


async def test_on_message_lazily_tracks_new_puzzle_channel():
    cog = _make_cog()
    # 200 isn't in the cached set yet; the lazy lookup finds it and captures immediately.
    with patch.object(cog, "_lookup_puzzle_channel", return_value=True) as look:
        await cog.on_message(_msg(mid=9, cid=200, author_id=1, is_bot=False, content="hi"))
    assert cog._queue.get_nowait()["channel_id"] == 200
    assert 200 in cog._puzzle_channels
    # Second message in the same channel is served from cache, no extra DB hit.
    with patch.object(cog, "_lookup_puzzle_channel", return_value=True) as look2:
        await cog.on_message(_msg(mid=10, cid=200, author_id=1, is_bot=False, content="again"))
    look2.assert_not_called()
    assert look.call_count == 1


async def test_on_message_enqueues_insert_for_puzzle_channel():
    cog = _make_cog()
    await cog.on_message(_msg(mid=1, cid=100, author_id=1, is_bot=False, content="hi"))
    rec = cog._queue.get_nowait()
    assert rec["op"] == "insert" and rec["id"] == 1 and rec["channel_id"] == 100


# --- Dedicated DB connection (regression: shared `mydb` used from a background
# thread caused a SIGABRT heap-corruption crash under concurrent access) --------

def test_load_puzzle_channels_reads_through_bridge_channels_conn():
    from bot.cogs.bridge import MessageBridge
    import bot.store as store

    dedicated = MagicMock()
    dedicated.dict_cursor.return_value.fetchall.return_value = [{"channel_id": 100}]
    shared_mydb = MagicMock()

    with patch.object(store, "bridge_channels_conn", dedicated), \
         patch.object(store, "mydb", shared_mydb):
        result = MessageBridge._load_puzzle_channels()

    assert result == {100}
    dedicated.dict_cursor.assert_called_once()
    shared_mydb.dict_cursor.assert_not_called()


def test_lookup_puzzle_channel_reads_through_bridge_channels_conn():
    from bot.cogs.bridge import MessageBridge
    import bot.store as store

    dedicated = MagicMock()
    dedicated.dict_cursor.return_value.fetchone.return_value = {"1": 1}
    shared_mydb = MagicMock()

    with patch.object(store, "bridge_channels_conn", dedicated), \
         patch.object(store, "mydb", shared_mydb):
        result = MessageBridge._lookup_puzzle_channel(777)

    assert result is True
    dedicated.dict_cursor.assert_called_once()
    shared_mydb.dict_cursor.assert_not_called()


async def test_listeners_inert_when_worker_not_running():
    # Disabled/not-started state: cog_load never ran, so _worker is None.
    cog = _make_cog()
    cog._worker = None
    assert cog._worker is None

    edit_payload = MagicMock(); edit_payload.message_id = 1; edit_payload.data = {"content": "x"}
    await cog.on_raw_message_edit(edit_payload)

    del_payload = MagicMock(); del_payload.message_id = 1
    del_payload.channel_id = 100; del_payload.guild_id = 42
    await cog.on_raw_message_delete(del_payload)

    assert cog._queue.empty()


async def test_worker_insert_writes_row():
    cog = _make_cog()
    rec = {"op": "insert", "id": 1, "channel_id": 100, "guild_id": 42, "author_id": 1,
           "author_name": "Ann", "author_avatar": None, "kind": 0, "content": "hi",
           "reference_id": None, "created_at": "2026-07-06 00:00:00", "attachments": []}
    with patch("bot.cogs.bridge.MessageDb") as db:
        await cog._handle(rec)
    db.write.assert_called_once()
    assert db.write.call_args.kwargs["id"] == 1


def test_normalize_embeds_reduces_to_subset():
    from bot.cogs.bridge import _normalize_embeds
    raw = [{
        "title": "SOLVED!", "description": "great work", "url": "http://h/p",
        "color": 0x00ff00, "type": "rich",  # 'type' dropped
        "fields": [{"name": "Follow-up", "value": "use !unsolve", "inline": True}],
        "footer": {"text": "pinned", "icon_url": "http://i"},  # icon_url dropped
    }]
    assert _normalize_embeds(raw) == [{
        "title": "SOLVED!", "description": "great work", "url": "http://h/p",
        "color": 0x00ff00,
        "fields": [{"name": "Follow-up", "value": "use !unsolve", "inline": True}],
        "footer": "pinned",
    }]


def test_normalize_embeds_empty_and_junk():
    from bot.cogs.bridge import _normalize_embeds, _embeds_json
    assert _normalize_embeds([]) == []
    assert _normalize_embeds(None) == []
    assert _embeds_json([]) is None  # nothing worth storing


async def test_on_message_captures_embed_json():
    import json
    from bot.cogs.bridge import _normalize_embeds
    cog = _make_cog()
    embed = MagicMock()
    embed.to_dict.return_value = {"title": "SOLVED!", "description": "yay"}
    msg = _msg(mid=5, cid=100, author_id=999, is_bot=True, content="")
    msg.embeds = [embed]
    await cog.on_message(msg)
    rec = cog._queue.get_nowait()
    assert json.loads(rec["embeds"]) == _normalize_embeds([{"title": "SOLVED!", "description": "yay"}])


async def test_worker_insert_passes_embeds():
    cog = _make_cog()
    rec = {"op": "insert", "id": 1, "channel_id": 100, "guild_id": 42, "author_id": 999,
           "author_name": "Bot", "author_avatar": None, "kind": 1, "content": "",
           "embeds": '[{"title": "SOLVED!"}]', "reference_id": None,
           "created_at": "2026-07-06 00:00:00", "attachments": []}
    with patch("bot.cogs.bridge.MessageDb") as db:
        await cog._handle(rec)
    assert db.write.call_args.kwargs["embeds"] == '[{"title": "SOLVED!"}]'


async def test_worker_skips_first_welcome_embed():
    cog = _make_cog()
    rec = {"op": "insert", "id": 1, "channel_id": 100, "guild_id": 42, "author_id": 999,
           "author_name": "Bot", "author_avatar": None, "kind": 1, "content": "",
           "embeds": '[{"description": "Welcome to the puzzle channel"}]',
           "reference_id": None, "created_at": "t", "attachments": []}
    with patch("bot.cogs.bridge.MessageDb") as db:
        db.channel_has_messages.return_value = False  # empty channel -> this is the welcome
        await cog._handle(rec)
    db.write.assert_not_called()
    assert 100 in cog._seen_channels


async def test_worker_keeps_later_solve_embed_in_same_channel():
    cog = _make_cog()
    welcome = {"op": "insert", "id": 1, "channel_id": 100, "guild_id": 42, "author_id": 999,
               "author_name": "Bot", "author_avatar": None, "kind": 1, "content": "",
               "embeds": '[{"description": "Welcome"}]', "reference_id": None,
               "created_at": "t", "attachments": []}
    solve = {**welcome, "id": 2, "embeds": '[{"title": "SOLVED!"}]'}
    with patch("bot.cogs.bridge.MessageDb") as db:
        db.channel_has_messages.return_value = False
        await cog._handle(welcome)  # skipped (marks channel seen)
        await cog._handle(solve)    # channel already seen -> stored, no re-check
    db.write.assert_called_once()
    assert db.write.call_args.kwargs["id"] == 2
    db.channel_has_messages.assert_called_once()  # only the first insert consulted the DB


async def test_worker_keeps_human_first_message_on_rollout():
    # Bridge newly enabled on an existing channel (DB empty), first captured message
    # is a human line -> must NOT be swallowed.
    cog = _make_cog()
    rec = {"op": "insert", "id": 1, "channel_id": 100, "guild_id": 42, "author_id": 7,
           "author_name": "Ann", "author_avatar": None, "kind": 0, "content": "hello",
           "embeds": None, "reference_id": None, "created_at": "t", "attachments": []}
    with patch("bot.cogs.bridge.MessageDb") as db:
        db.channel_has_messages.return_value = False
        await cog._handle(rec)
    db.write.assert_called_once()


async def test_worker_delete_unlinks_files(tmp_path):
    cog = _make_cog()
    f = tmp_path / "g" / "c" / "1_a.png"; f.parent.mkdir(parents=True); f.write_bytes(b"x")
    with patch("bot.cogs.bridge.MessageDb") as db, \
         patch("bot.cogs.bridge.media_root", return_value=tmp_path):
        db.delete_message.return_value = ["g/c/1_a.png"]
        await cog._handle({"op": "delete", "id": 1})
    db.delete_message.assert_called_once_with(1)
    assert not f.exists()


def test_kind_relay_webhook_is_human_unknown_webhook_is_other_bot():
    from types import SimpleNamespace
    from bot.core import channel_relay
    from bot.cogs.bridge import KIND_HUMAN, KIND_THIS_BOT, KIND_OTHER_BOT
    cog = _make_cog()
    channel_relay._hooks.clear()
    channel_relay._hooks[100] = SimpleNamespace(id=777)
    try:
        relay = _msg(mid=1, cid=100, author_id=777, is_bot=True, content="reply")
        relay.webhook_id = 777
        assert cog._kind_for(relay) == KIND_HUMAN
        other = _msg(mid=2, cid=100, author_id=778, is_bot=True, content="x")
        other.webhook_id = 778
        assert cog._kind_for(other) == KIND_OTHER_BOT
        # this-bot check still wins, even if its id were somehow a relay hook id
        mine = _msg(mid=3, cid=100, author_id=999, is_bot=True, content="x")
        mine.webhook_id = 777
        assert cog._kind_for(mine) == KIND_THIS_BOT
    finally:
        channel_relay._hooks.clear()


# --- Hunt general channels (chat extension's dashboard view) -----------------

async def test_on_message_captures_hunt_general_channel_without_puzzle_lookup():
    cog = _make_cog()
    cog._hunt_channels = {300}
    with patch.object(cog, "_lookup_puzzle_channel", return_value=False) as look:
        await cog.on_message(_msg(mid=5, cid=300, author_id=1, is_bot=False, content="hi"))
    assert cog._queue.get_nowait()["channel_id"] == 300
    look.assert_not_called()


async def test_worker_keeps_first_bot_embed_in_hunt_general_channel():
    """The first-welcome skip is for brand-new puzzle channels. A hunt general
    channel already has history when mirroring starts, so its first bot embed
    (e.g. a solve announcement) is a real message and must be stored."""
    cog = _make_cog()
    cog._hunt_channels = {300}
    rec = {"op": "insert", "id": 1, "channel_id": 300, "guild_id": 42, "author_id": 999,
           "author_name": "Bot", "author_avatar": None, "kind": 1, "content": "",
           "embeds": '[{"title": "SOLVED!"}]',
           "reference_id": None, "created_at": "t", "attachments": []}
    with patch("bot.cogs.bridge.MessageDb") as db:
        db.channel_has_messages.return_value = False
        await cog._handle(rec)
    db.write.assert_called_once()


def test_load_hunt_channels_reads_through_bridge_channels_conn():
    from bot.cogs.bridge import MessageBridge
    import bot.store as store

    dedicated = MagicMock()
    dedicated.dict_cursor.return_value.fetchall.return_value = [{"channel_id": 300}]
    shared_mydb = MagicMock()

    with patch.object(store, "bridge_channels_conn", dedicated), \
         patch.object(store, "mydb", shared_mydb):
        result = MessageBridge._load_hunt_channels()

    assert result == {300}
    sql = dedicated.dict_cursor.return_value.execute.call_args.args[0]
    assert "FROM hunts" in sql
    shared_mydb.dict_cursor.assert_not_called()


async def test_on_message_lazily_tracks_a_new_hunts_general_channel():
    """A hunt made since the last refresh: its general channel is not in
    _hunt_channels yet, so the lazy lookup must find it on the first message."""
    cog = _make_cog()
    with patch.object(cog, "_lookup_puzzle_channel", return_value=False), \
         patch.object(cog, "_lookup_hunt_channel", side_effect=lambda cid: cid == 300) as look, \
         patch.object(cog, "_lookup_group_channel", return_value=False):
        await cog.on_message(_msg(mid=5, cid=300, author_id=1, is_bot=False, content="hi"))
        await cog.on_message(_msg(mid=6, cid=301, author_id=1, is_bot=False, content="no"))
        await cog.on_message(_msg(mid=7, cid=300, author_id=1, is_bot=False, content="again"))
    assert [cog._queue.get_nowait()["id"] for _ in range(2)] == [5, 7]
    assert cog._queue.empty()
    assert 300 in cog._hunt_channels and 301 not in cog._hunt_channels
    assert [c.args for c in look.call_args_list] == [(300,), (301,)]


# --- Group general chats -------------------------------------------------------

@contextmanager
def _lookups(cog, *, chats=()):
    """The three lazy lookups faked: only *chats* are any group's."""
    with patch.object(cog, "_lookup_puzzle_channel", return_value=False) as puzzle, \
         patch.object(cog, "_lookup_hunt_channel", return_value=False) as hunt, \
         patch.object(cog, "_lookup_group_channel",
                      side_effect=lambda cid: cid in chats) as group:
        yield puzzle, hunt, group


def _queued(cog):
    return [cog._queue.get_nowait()["id"] for _ in range(cog._queue.qsize())]


async def test_the_first_message_in_a_chat_made_a_moment_ago_is_mirrored():
    cog = _make_cog()
    with _lookups(cog, chats={500}) as (_, _, group):
        await cog.on_message(_msg(mid=1, cid=500, author_id=1, is_bot=False, content="hi"))
        await cog.on_message(_msg(mid=2, cid=500, author_id=1, is_bot=False, content="again"))
    assert _queued(cog) == [1, 2]
    group.assert_called_once_with(500)


async def test_messages_arriving_while_a_new_chat_is_looked_up_are_all_mirrored():
    cog = _make_cog()
    with _lookups(cog, chats={500}) as (puzzle, hunt, group):
        await asyncio.gather(*(
            cog.on_message(_msg(mid=i, cid=500, author_id=1, is_bot=False, content="x"))
            for i in (1, 2, 3)))
    assert _queued(cog) == [1, 2, 3]
    assert (puzzle.call_count, hunt.call_count, group.call_count) == (1, 1, 1)


async def test_a_failed_lookup_loses_only_the_message_that_made_it():
    """Messages waiting on a shared lookup that fails look for themselves, and a
    failure is not remembered as "nobody's channel"."""
    cog = _make_cog()
    with _lookups(cog, chats={500}) as (puzzle, _, _):
        puzzle.side_effect = [RuntimeError("db"), RuntimeError("db"), False, False]
        with pytest.raises(RuntimeError):
            await cog.on_message(_msg(mid=1, cid=500, author_id=1, is_bot=False, content="x"))
        assert 500 not in cog._non_puzzle_channels
        results = await asyncio.gather(*(
            cog.on_message(_msg(mid=i, cid=500, author_id=1, is_bot=False, content="x"))
            for i in (2, 3, 4)), return_exceptions=True)
    assert [type(r) for r in results] == [RuntimeError, type(None), type(None)]
    assert sorted(_queued(cog)) == [3, 4]
    assert 500 not in cog._non_puzzle_channels


async def test_an_unrelated_channel_costs_one_group_lookup_per_refresh():
    cog = _make_cog()
    with _lookups(cog) as (_, _, group):
        await asyncio.gather(*(
            cog.on_message(_msg(mid=i, cid=777, author_id=1, is_bot=False, content="x"))
            for i in (1, 2, 3)))
        await cog.on_message(_msg(mid=4, cid=777, author_id=1, is_bot=False, content="x"))
        assert group.call_count == 1
        await _one_refresh(cog)
        await cog.on_message(_msg(mid=5, cid=777, author_id=1, is_bot=False, content="x"))
        await cog.on_message(_msg(mid=6, cid=777, author_id=1, is_bot=False, content="x"))
        assert group.call_count == 2
    assert cog._queue.empty()


async def _one_refresh(cog):
    """One pass of the refresh loop, with nothing stored to load."""
    with patch.object(cog, "_load_puzzle_channels", return_value=set()), \
         patch.object(cog, "_load_hunt_channels", return_value=set()), \
         patch.object(cog, "_load_group_channels", return_value=set()), \
         patch("bot.cogs.bridge.asyncio.sleep",
               AsyncMock(side_effect=[None, asyncio.CancelledError])):
        with pytest.raises(asyncio.CancelledError):
            await cog._refresh_loop()


async def test_the_refresh_reloads_the_chats():
    cog = _make_cog()
    with patch.object(cog, "_load_puzzle_channels", return_value=set()), \
         patch.object(cog, "_load_hunt_channels", return_value=set()), \
         patch.object(cog, "_load_group_channels", return_value={500}), \
         patch("bot.cogs.bridge.asyncio.sleep",
               AsyncMock(side_effect=[None, asyncio.CancelledError])):
        with pytest.raises(asyncio.CancelledError):
            await cog._refresh_loop()
    with _lookups(cog) as (puzzle, _, group):
        await cog.on_message(_msg(mid=1, cid=500, author_id=1, is_bot=False, content="hi"))
    assert _queued(cog) == [1]
    puzzle.assert_not_called()
    group.assert_not_called()


async def test_a_chat_recorded_after_its_channel_was_judged_unrelated_is_mirrored_at_once():
    """!reconcile, the start-up adoption or a fold can record a channel that
    spoke, and was found to be nothing, a moment before."""
    from bot.store.mysqldb import MySQLTagGroupJsonDb
    groups = MySQLTagGroupJsonDb(mydb=MagicMock())
    cog = _make_cog()
    cog._worker = None
    with patch("bot.cogs.bridge.TagGroupJsonDb", groups), \
         patch("bot.cogs.bridge.config") as config, \
         patch("bot.cogs.bridge.aiohttp.ClientSession", return_value=AsyncMock()), \
         patch.object(cog, "_load_puzzle_channels", return_value=set()), \
         patch.object(cog, "_load_hunt_channels", return_value=set()), \
         patch.object(cog, "_load_group_channels", return_value=set()), \
         patch.object(cog, "_drain", AsyncMock()), \
         _lookups(cog) as (_, _, group):
        config.web_bridge_enabled = True
        await cog.cog_load()
        await cog.on_message(_msg(mid=1, cid=500, author_id=1, is_bot=False, content="before"))
        assert cog._queue.empty()
        groups.set_chat_channel(9, 500)
        await cog.on_message(_msg(mid=2, cid=500, author_id=1, is_bot=False, content="after"))
        assert _queued(cog) == [2]
        group.assert_called_once_with(500)      # no second lookup to get there
        await cog.cog_unload()
    assert groups.on_chat_stored is None


async def test_worker_keeps_first_bot_embed_in_a_group_chat():
    """A chat is mirrored from its first message: it may be an old channel with
    history, so its first bot embed is not a new puzzle's welcome."""
    cog = _make_cog()
    with _lookups(cog, chats={500}):
        await cog.on_message(_msg(mid=1, cid=500, author_id=999, is_bot=True, content=""))
    rec = {**cog._queue.get_nowait(), "embeds": '[{"title": "Plum"}]'}
    with patch("bot.cogs.bridge.MessageDb") as db:
        db.channel_has_messages.return_value = False
        await cog._handle(rec)
    db.write.assert_called_once()


@pytest.mark.parametrize("method, row, expected", [
    ("_load_group_channels", [{"chat_channel_id": 500}], {500}),
    ("_lookup_group_channel", {"1": 1}, True),
])
def test_group_chat_reads_go_through_bridge_channels_conn(method, row, expected):
    from bot.cogs.bridge import MessageBridge
    import bot.store as store

    dedicated = MagicMock()
    cursor = dedicated.dict_cursor.return_value
    cursor.fetchall.return_value = row
    cursor.fetchone.return_value = row
    shared_mydb = MagicMock()
    with patch.object(store, "bridge_channels_conn", dedicated), \
         patch.object(store, "mydb", shared_mydb):
        args = () if method == "_load_group_channels" else (500,)
        assert getattr(MessageBridge, method)(*args) == expected
    sql = cursor.execute.call_args.args[0]
    assert "FROM tag_group" in sql and "chat_channel_id" in sql
    shared_mydb.dict_cursor.assert_not_called()
