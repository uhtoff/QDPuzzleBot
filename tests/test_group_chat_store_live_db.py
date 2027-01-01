"""tag_group.chat_channel_id, its setter and its lookups (LIVE puzzlebot_test, migration 095)."""
from bot.store import GuildSettingsDb, TagGroupJsonDb, mydb
from tests.conftest import live_hunt_id


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _group(name):
    return _exec("INSERT INTO tag_group (hunt_id, name) VALUES (%s, %s)", (live_hunt_id(), name))


def _drop(*gids):
    for gid in gids:
        _exec("DELETE FROM tag_group WHERE id = %s", (gid,))


def _stored(gid):
    return TagGroupJsonDb.get_by_attr(id=gid).chat_channel_id


def test_set_chat_channel_round_trips():
    a, b = _group("chat-a"), _group("chat-b")
    try:
        assert _stored(a) == 0
        TagGroupJsonDb.set_chat_channel(a, 111)
        TagGroupJsonDb.set_chat_channel(b, 222)
        assert _stored(a) == 111
        assert _stored(b) == 222
        assert TagGroupJsonDb.get_by_chat_channel(222).id == b
        TagGroupJsonDb.set_chat_channel(a, None)
        assert _stored(a) == 0
        assert _stored(b) == 222
    finally:
        _drop(a, b)


def test_get_chat_owners_finds_only_chats():
    a, b = _group("chat-a"), _group("chat-b")
    try:
        TagGroupJsonDb.set_chat_channel(a, 111)
        TagGroupJsonDb.set_chat_channel(b, 222)
        assert TagGroupJsonDb.get_chat_owners([222, 333, 111]) == {111: a, 222: b}
        assert TagGroupJsonDb.get_chat_owners({333}) == {}
        assert TagGroupJsonDb.get_chat_owners(()) == {}
    finally:
        _drop(a, b)


def test_a_stale_commit_does_not_clear_the_chat():
    gid = _group("chat-stale")
    try:
        stale = TagGroupJsonDb.get_by_attr(id=gid)
        TagGroupJsonDb.set_chat_channel(gid, 111)
        TagGroupJsonDb.commit(stale)
        assert _stored(gid) == 111
    finally:
        _drop(gid)


def test_channel_type_of_a_chat_is_group():
    gid = _group("chat-type")
    try:
        TagGroupJsonDb.set_chat_channel(gid, 111)
        assert GuildSettingsDb.get_channel_type(111) == "Group"
    finally:
        _drop(gid)


def test_get_by_chat_channel_ignores_zero_and_null():
    gid = _group("chat-unset")
    try:
        assert TagGroupJsonDb.get_by_chat_channel(0) is None
        assert TagGroupJsonDb.get_by_chat_channel(None) is None
    finally:
        _drop(gid)


async def test_the_dashboard_finds_a_chats_hunt_and_lists_the_hunts_chats():
    from bot.web import data
    a, b, bare = _group("Plum"), _group("Fern"), _group("Moss")
    try:
        TagGroupJsonDb.set_chat_channel(b, 7_000_000_000_000_002)
        TagGroupJsonDb.set_chat_channel(a, 7_000_000_000_000_001)
        assert (await data.get_hunt_by_channel_id(7_000_000_000_000_001))["id"] == live_hunt_id()
        assert await data.get_hunt_by_channel_id(7_000_000_000_000_003) is None
        TagGroupJsonDb.set_url(a, "https://hunt.example/plum")
        ours = [g for g in await data.get_group_chats(live_hunt_id()) if g["id"] in (a, b, bare)]
        assert ours == [{"id": a, "name": "Plum", "chat_channel_id": 7_000_000_000_000_001,
                         "url": "https://hunt.example/plum"},
                        {"id": b, "name": "Fern", "chat_channel_id": 7_000_000_000_000_002, "url": None}]
        assert await data.get_group_chats(live_hunt_id() + 1_000_000) == []
    finally:
        _drop(a, b, bare)


def test_a_hunts_recorded_channels_are_found():
    """Its general and voice channels and a multi-team hunt's two, and no other id."""
    from bot.store import HuntJsonDb
    ids = [7_000_000_000_000_011 + i for i in range(5)]
    old = HuntJsonDb.get_by_attr(id=live_hunt_id())
    team = _exec("INSERT INTO multi_team_hunts (hub_guild_id, name, no_spoiler_channel_id, "
                 "finishers_channel_id, created_at) VALUES (1, 'chat-mt', %s, %s, NOW())",
                 (ids[2], ids[3]))
    try:
        _exec("UPDATE hunts SET channel_id = %s, voice_channel_id = %s WHERE id = %s",
              (ids[0], ids[1], old.id))
        assert HuntJsonDb.recorded_channel_ids(ids) == set(ids[:4])
        assert HuntJsonDb.recorded_channel_ids([ids[1], ids[4]]) == {ids[1]}
        assert HuntJsonDb.recorded_channel_ids(()) == set()
    finally:
        _exec("UPDATE hunts SET channel_id = %s, voice_channel_id = %s WHERE id = %s",
              (old.channel_id or None, old.voice_channel_id or None, old.id))
        _exec("DELETE FROM multi_team_hunts WHERE id = %s", (team,))
