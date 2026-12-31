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
